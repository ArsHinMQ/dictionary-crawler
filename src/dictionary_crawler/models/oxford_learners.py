from pydantic import BaseModel

from dictionary_crawler.models.common import CEFRLevel


class OxfordLearnersExample(BaseModel):
    example: str
    labels: list[str] | None


class OxfordLearnersSenseCollocation(BaseModel):
    rule: str
    collocations_list: list[str]


class OxfordLearnersSenseTopic(BaseModel):
    topic: str
    cefr_level: CEFRLevel


class OxfordLearnersSense(BaseModel):
    semantic_domain: str
    definition: str
    synonyms: list[str] | None
    topics: list[OxfordLearnersSenseTopic] | None
    cefr_level: CEFRLevel | None
    grammar_labels: list[str] | None
    labels: list[str] | None
    examples: list[OxfordLearnersExample] | None
    collocations: list[OxfordLearnersSenseCollocation] | None


class OxfordLearnersPronunciation(BaseModel):
    phonetic: str
    pronunciation_url: str


class OxfordLearnersDefinitionVerbForm(BaseModel):
    prefix: str
    form: str
    pronunciations: list[OxfordLearnersPronunciation] | None


class OxfordLearnersIdiomSense(BaseModel):
    definition: str
    examples: list[OxfordLearnersExample] | None


class OxfordLearnersIdiom(BaseModel):
    idiom: str
    senses: list[OxfordLearnersIdiomSense]


class OxfordLearnersDefinition(BaseModel):
    headword: str
    part_of_speech: str
    pronunciations: list[OxfordLearnersPronunciation]
    cefr_level: CEFRLevel | None
    senses: list[OxfordLearnersSense]
    verb_forms: list[OxfordLearnersDefinitionVerbForm] | None
    idioms: list[OxfordLearnersIdiom] | None
    phrasal_verbs: list[str] | None


class OxfordLearnersPage(BaseModel):
    search_term: str
    definitions: list[OxfordLearnersDefinition]
