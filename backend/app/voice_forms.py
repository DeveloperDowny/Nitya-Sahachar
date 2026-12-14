"""Filling forms by voice: a helper describes their parent in their own words (Hindi, Marathi or English),
and the description becomes form fields they can check and correct before saving.

  recording --Sarvam speech-to-text--> transcript --Gemini--> {full_name, age, city, medicine_name, ...}

Without a Gemini key, the transcript is still returned so the helper can see what was heard and type the rest.
"""

import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app import care, llm

log = logging.getLogger("sahachar.voice_forms")


class ElderDraft(BaseModel):
    full_name: Optional[str] = None
    name_local: Optional[str] = Field(default=None, description="the elder's name written in Devanagari")
    relation: Optional[str] = Field(default=None, description=f"the SPEAKER's relation to the elder, one of {care.RELATIONS}")
    language: Optional[Literal["hi", "mr"]] = Field(default=None, description="language the elder prefers: hi or mr")
    age: Optional[int] = None
    city: Optional[str] = None
    phone: Optional[str] = None
    medicine_name: Optional[str] = None
    condition: Optional[str] = Field(default=None, description="what the medicine is for, e.g. BP, diabetes, heart")
    dose_per_day: Optional[int] = None
    tablets_left: Optional[int] = None
    neighbour_name: Optional[str] = None


PROMPT = """A family member, or a care worker of an elder-care programme, is describing an elderly person they care
for, so an AI phone companion can call them every morning. They may speak Hindi, Marathi, English or a mix.
Extract only what they actually said.
- relation is how the SPEAKER is related to the elder ("my mother" said by a man is "son", by a woman "daughter";
  a care worker, volunteer, ASHA or nurse of a programme is "care volunteer"; if it is unclear, leave relation
  empty). Allowed: {relations}.
- language: the language the elder is comfortable in, "hi" (Hindi) or "mr" (Marathi). Leave empty if not said.
- name_local: the elder's name in Devanagari if you can write it confidently, e.g. "Kaushalya" -> "कौशल्या".
- medicine_name: brand or medicine name; condition: what it's for (BP, diabetes, heart, thyroid...).
- dose_per_day: tablets per day as a number ("twice a day" = 2); tablets_left only if they said how many are at home.
Return JSON only. The description:
{text}"""


def extract(text):
    """Fields found in a description. Returns (fields dict, source) where source is 'gemini' or 'none'."""
    if not text.strip() or not llm.available():
        return {}, "none"
    try:
        draft = llm.generate_json(PROMPT.format(relations=", ".join(care.RELATIONS), text=text), ElderDraft)
    except Exception as err:
        log.warning("Could not read the description: %s", err)
        return {}, "none"
    fields = {k: v for k, v in draft.model_dump().items() if v not in (None, "")}
    if fields.get("relation") not in care.RELATIONS:
        fields.pop("relation", None)
    log.info("Extracted fields: %s", json.dumps(list(fields), ensure_ascii=False))
    return fields, "gemini"
