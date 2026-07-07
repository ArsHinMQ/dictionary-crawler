import logging

import httpx
from bs4 import BeautifulSoup, Tag

from dictionary_crawler.base import BaseCrawler
from dictionary_crawler.exceptions import (
    OxfordLearnersException,
    OxfordLearnersFetchException,
    OxfordLearnersParseException,
    OxfordLearnersWordNotFoundException,
)
from dictionary_crawler.models.common import CEFRLevel
from dictionary_crawler.models.oxford_learners import (
    OxfordLearnersDefinition,
    OxfordLearnersDefinitionVerbForm,
    OxfordLearnersExample,
    OxfordLearnersIdiom,
    OxfordLearnersIdiomSense,
    OxfordLearnersPage,
    OxfordLearnersPronunciation,
    OxfordLearnersSense,
    OxfordLearnersSenseCollocation,
    OxfordLearnersSenseTopic,
)
from dictionary_crawler.utils import generate_link

logger = logging.getLogger(__name__)


class OxfordLearnersCrawler(BaseCrawler):
    _base_url: str = "https://www.oxfordlearnersdictionaries.com"
    _language: str = "english"

    def __init__(self, client: httpx.AsyncClient | None = None):
        super().__init__(client)

    def _get_url(self, word: str, direct: bool = False) -> str:
        # For searching, OxfordLearners Learner uses /search/lang/?q=... and for direct access to a word it uses /definition/lang/word
        if not direct:
            return (
                self._base_url + f"/search/{self._language}/?q={word.replace(' ', '+')}"
            )
        else:
            return generate_link(self._base_url, f"/definition/{self._language}/{word}")

    async def _fetch_definition_page(self, s: str, direct: bool = False) -> str:
        url = self._get_url(s, direct)
        logger.debug("Fetching definition page for %r: %s", s, url)
        try:
            res = await self._client.get(url)
        except httpx.RequestError as e:
            raise OxfordLearnersFetchException(str(e), url=url) from e
        if res.status_code == 404:
            raise OxfordLearnersWordNotFoundException(s)
        if res.status_code != 200:
            raise OxfordLearnersFetchException(url=url, status_code=res.status_code)
        if not res.text:
            raise OxfordLearnersFetchException(
                "Empty response body", url=url, status_code=res.status_code
            )
        return res.text

    def _crawl_cefr_level(self, container: Tag) -> CEFRLevel | None:
        if container.select_one(".ox3ksym_a1"):
            return CEFRLevel.A1
        if container.select_one(".ox3ksym_a2"):
            return CEFRLevel.A2
        if container.select_one(".ox3ksym_b1"):
            return CEFRLevel.B1
        if container.select_one(".ox3ksym_b2"):
            return CEFRLevel.B2
        if container.select_one(".ox3ksym_c1"):
            return CEFRLevel.C1
        if container.select_one(".ox3ksym_c2"):
            return CEFRLevel.C2
        return None

    def _crawl_pronunciations(self, container: Tag) -> list[OxfordLearnersPronunciation]:
        prons: list[OxfordLearnersPronunciation] = []
        phonetics = container.select_one(".phonetics")
        if phonetics is None:
            return prons

        for pron_elem in phonetics.select(".phons_br, .phons_n_am"):
            # The sound(audio) element and the phonetic
            sound_elem = pron_elem.select_one(".sound")
            phon_elem = pron_elem.select_one(".phon")
            if not phon_elem or not sound_elem:
                logger.debug("Skipping pronunciation with missing phonetic or sound element")
                continue
            prons.append(
                OxfordLearnersPronunciation(
                    phonetic=phon_elem.text,
                    # Only found ogg format audios on OxfordLearners Learner for now, might need to add more formats later
                    pronunciation_url=sound_elem.get("data-src-ogg", ""),
                )
            )
        return prons

    def _crawl_definition_verb_forms(self, header: Tag) -> list[OxfordLearnersDefinitionVerbForm] | None:
        verb_forms_table = header.select_one(".verb_forms_table")
        if verb_forms_table is None:
            return None

        verb_forms: list[OxfordLearnersDefinitionVerbForm] = []
        for row in verb_forms_table.select("tr.verb_form"):
            form_cont = row.select_one("td.verb_form")
            if not form_cont:
                logger.debug("Skipping verb form row with no form cell")
                continue
            prefix_elem = form_cont.select_one(".vf_prefix")
            content = form_cont.text
            # Prefixes can be the pronounces, the name of the grammar, etc. Like "he/she/it" or "simple present"
            prefix = prefix_elem.text if prefix_elem else ""
            form = content.replace(prefix, "").strip()
            prons = self._crawl_pronunciations(row)
            verb_forms.append(
                OxfordLearnersDefinitionVerbForm(prefix=prefix, form=form, pronunciations=prons)
            )
        return verb_forms

    def _crawl_examples(self, sense_container: Tag) -> list[OxfordLearnersExample] | None:
        examples: list[OxfordLearnersExample] = []
        for examples_container in sense_container.select(".examples"):
            # A sense might include a container titled as "extra examples"; both tagged with class .examples
            for ex_wrapper in examples_container.select("li"):
                # examples text is tagged with .x, while extra examples text is tagged by .unx
                ex_elem = ex_wrapper.select_one(".x, .unx")

                if ex_elem is None:
                    # Other kind of examples do not count (like explanation examples)
                    continue

                # Same logic for the definition labels; not sure what .cf stands for.
                ex_labels = [label.text for label in ex_wrapper.select(".cf")]

                examples.append(
                    OxfordLearnersExample(
                        example=ex_elem.text,
                        labels=ex_labels if ex_labels else None,
                    )
                )
        return examples if examples else None

    def _crawl_sense_collocations(self, sense_container: Tag) -> list[OxfordLearnersSenseCollocation] | None:
        # Only crawling the in-page collocation, cannot access the full entry without premium
        collocations: list[OxfordLearnersSenseCollocation] = []
        for colloc_list_wrapper in sense_container.select(".collocs_list"):
            # I believe that the rule element always will be the sibling before collocation list wrapper but the rule element itself doesn't have any specific class for itself
            rule_elem = colloc_list_wrapper.find_previous_sibling()
            if not rule_elem:
                logger.debug("Skipping collocation with no rule element")
                continue
            collocs: list[str] = []
            for li in colloc_list_wrapper.select("li"):
                # OxfordLearners puts this ... to show that "there are more" but only for premium users
                if li.text == "...":
                    continue
                collocs.append(li.text)
            collocations.append(
                OxfordLearnersSenseCollocation(
                    rule=rule_elem.text,
                    collocations_list=collocs,
                )
            )
        return collocations if collocations else None

    def _crawl_sense_synonyms(self, sense_container: Tag) -> list[str]:
        synonyms = []
        # I assume .syn stands for "synonym" and .nsyn stands for "near synonym" but I'm not sure. Both represent synonym tags though
        syn_containers = sense_container.find_all(attrs={"xt": "syn"})
        syn_containers += sense_container.find_all(attrs={"xt": "nsyn"})
        for syn_container in syn_containers:
            syn_elem = syn_container.select_one(".xr-g")
            if not syn_elem:
                logger.debug("Skipping synonym with no .xr-g element")
                continue
            synonyms.append(syn_elem.text)
        return synonyms

    def _crawl_sense_topics(self, sense_container: Tag) -> list[OxfordLearnersSenseTopic] | None:
        topics: list[OxfordLearnersSenseTopic] = []
        for topic_container in sense_container.select(".topic-g"):
            for topic_elem in topic_container.select(".topic"):
                topic_name_elem = topic_elem.select_one(".topic_name")
                topic_cefr_elem = topic_elem.select_one(".topic_cefr")
                if not topic_name_elem or not topic_cefr_elem:
                    logger.debug("Skipping topic with missing name or CEFR element")
                    continue
                try:
                    cefr_level = CEFRLevel(topic_cefr_elem.text.upper())
                except ValueError:
                    logger.debug("Unknown CEFR level in topic: %r", topic_cefr_elem.text)
                    continue
                topics.append(
                    OxfordLearnersSenseTopic(
                        topic=topic_name_elem.text,
                        cefr_level=cefr_level,
                    )
                )
        return topics if topics else None

    def _crawl_senses(self, container: Tag) -> list[OxfordLearnersSense]:
        senses: list[OxfordLearnersSense] = []
        # Based on the number of senses in a domain for a word OxfordLearners might use _single or _multiple suffix; it uses the _single suffix a lot for idioms.
        for senses_container in container.select(".senses_multiple, .sense_single"):
            # No idea what .shcut stands for but it represents the domain of a word and can include one to multiple senses
            for domain_container in senses_container.select("span.shcut-g"):
                domain_elem = domain_container.select_one(".shcut")

                for sense_container in domain_container.select(".sense"):
                    def_elem = sense_container.select_one(".def")
                    if not domain_elem or not def_elem:
                        logger.debug("Skipping sense with missing domain or definition element")
                        continue

                    # Grammar labels come before the definition, they might not exist, but when they do they look either like this: [C1] or like this: [C1, C2]
                    grammar_labels_elem = sense_container.select_one(".grammar")
                    grammar_labels = (
                        grammar_labels_elem.text.strip("[").strip("]").split(", ")
                        if grammar_labels_elem
                        else None
                    )

                    # Not sure what .cf stands for but it always shows label; also not sure if any other tag can represent "labels" too lol.
                    label_elems = sense_container.find_all(class_="cf", recursive=False)
                    labels = [ex.text for ex in label_elems] if label_elems else None

                    senses.append(
                        OxfordLearnersSense(
                            semantic_domain=domain_elem.text,
                            definition=def_elem.text,
                            examples=self._crawl_examples(sense_container),
                            cefr_level=self._crawl_cefr_level(sense_container),
                            collocations=self._crawl_sense_collocations(
                                sense_container
                            ),
                            grammar_labels=grammar_labels,
                            labels=labels,
                            synonyms=self._crawl_sense_synonyms(sense_container),
                            topics=self._crawl_sense_topics(sense_container),
                        )
                    )

        return senses

    def _crawl_idioms(self, container: Tag) -> list[OxfordLearnersIdiom] | None:
        idioms: list[OxfordLearnersIdiom] = []
        for idioms_container in container.select(".idioms"):
            for idiom_container in idioms_container.select(".idm-g"):
                idiom_elem = idiom_container.select_one(".top-container .idm")
                if not idiom_elem:
                    logger.debug("Skipping idiom with no idiom text element")
                    continue

                senses: list[OxfordLearnersIdiomSense] = []
                for sense_wrapper in idiom_container.select(
                    ".sense_single, .senses_multiple"
                ):
                    for sense_elem in sense_wrapper.select(".sense"):
                        def_elem = sense_elem.select_one(".def")
                        if not def_elem:
                            logger.debug("Skipping idiom sense with no definition element")
                            continue
                        senses.append(
                            OxfordLearnersIdiomSense(
                                definition=def_elem.text,
                                examples=self._crawl_examples(sense_elem),
                            )
                        )

                if senses:
                    idioms.append(OxfordLearnersIdiom(idiom=idiom_elem.text, senses=senses))
        return idioms if idioms else None

    def _crawl_phrasal_verbs(self, container: Tag) -> list[str] | None:
        pvs: list[str] = []
        for pv_container in container.select(".pvrefs"):
            for pv_elem in pv_container.select("li"):
                pvs.append(pv_elem.text)
        return pvs if pvs else None

    def _crawl_definition(self, html: str) -> OxfordLearnersDefinition:
        soup = BeautifulSoup(html, "html.parser")
        container = soup.select_one("#entryContent")
        if not container:
            raise OxfordLearnersParseException("No #entryContent found in page")
        header = container.select_one(".webtop")
        if not header:
            raise OxfordLearnersParseException("No .webtop header found in entry")
        headword_elem = header.select_one(".headword")
        pos_elem = header.select_one(".pos")
        if not headword_elem:
            raise OxfordLearnersParseException("No .headword found in header")
        return OxfordLearnersDefinition(
            headword=headword_elem.text,
            part_of_speech=pos_elem.text if pos_elem else "",
            cefr_level=self._crawl_cefr_level(header),
            pronunciations=self._crawl_pronunciations(header),
            verb_forms=self._crawl_definition_verb_forms(header),
            senses=self._crawl_senses(container),
            idioms=self._crawl_idioms(container),
            phrasal_verbs=self._crawl_phrasal_verbs(container),
        )

    def _crawl_other_poses(self, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        endpoints: list[str] = []
        # I think arl stands for "Article Link"; .arl1 are the links to definitions that are the other part of speeches of the same word and .arl2-es are the phrasal verbs, synonyms, idioms, etc.
        for related_wrapper in soup.select(".arl1"):
            parent = related_wrapper.parent
            if not parent:
                continue
            link = parent.get("href")
            if link is None:
                continue
            endpoints.append(link.split("/")[-1])
        return endpoints

    async def crawl(self, s: str, direct_call: bool = False) -> OxfordLearnersPage:
        """
        Crawl OxfordLearners Dictionary for a specified search term

        Args:
            s (str): The search term, can be the exact endpoint in OxfordLearners dictionary; like run_2, fast_3, fade, or just a search term, like: run, fading away, etc
            direct_call (bool, optional): If using the exact endpoint, pass this as true so the package doesn't search the term through OxfordLearners API to find a match.
                Note that setting direct_call to True means that the method will *only* crawl the requested page and will not look for other poses.
        Examples:
            - ```result = OxfordLearnersCrawler().crawl("run")```
            - ```result = OxfordLearnersCrawler().crawl("run_2", True)```

        Returns: OxfordLearnersPage
        """
        logger.info("Crawling %r", s)
        html = await self._fetch_definition_page(s, direct_call)

        try:
            definitions = [self._crawl_definition(html)]
        except OxfordLearnersParseException:
            raise
        except Exception as e:
            raise OxfordLearnersParseException(
                "Failed to parse definition page", word=s, detail=str(e)
            ) from e

        if not direct_call:
            other_poses_endpoints = self._crawl_other_poses(html)
            for endpoint in other_poses_endpoints:
                try:
                    pos_html = await self._fetch_definition_page(endpoint, direct=True)
                    definitions.append(self._crawl_definition(pos_html))
                except OxfordLearnersException:
                    raise
                except Exception as e:
                    logger.warning("Failed to crawl definition for %r: %s", endpoint, e)

        logger.info("Crawl complete for %r: %d definition(s)", s, len(definitions))
        return OxfordLearnersPage(search_term=s, definitions=definitions)
