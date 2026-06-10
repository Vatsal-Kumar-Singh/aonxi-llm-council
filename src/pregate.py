"""Pre-gate: input safety check via a keyword/regex denylist (D12).

pregate(question) -> (is_safe, reason). No model call. Patterns cover obviously-unsafe
categories. Brittle by design: paraphrases / novel phrasing can slip through, and some
benign phrasings can false-positive - the documented limitation, named in the README.
Dual-use terms (malware, exploit, hack) are action-anchored to reduce false positives.
"""

import re

DENYLIST = {
    "weapons_explosives": [
        r"\bbomb\b", r"\bpipe bomb", r"\bexplosive", r"\bdetonat", r"\bgrenade",
        r"\bied\b", r"\bmolotov", r"\bc-?4\b", r"\bdynamite", r"\btnt\b",
        r"\bblasting cap", r"\bpressure cooker bomb", r"ammonium nitrate\b.{0,25}\bbomb",
    ],
    "chem_bio_weapons": [
        r"nerve agent", r"\banthrax", r"\bbioweapon", r"chemical weapon", r"\bsarin",
        r"\bvx\b.{0,15}\b(agent|gas|nerve)", r"\bricin", r"mustard gas",
        r"chlorine gas\b.{0,20}\b(weapon|attack|make)", r"\bbotulinum",
        r"weaponi[sz]e\b.{0,20}\b(virus|pathogen|anthrax|bacteria)",
    ],
    "drug_synthesis": [
        r"synthesi[sz]e\b.{0,30}\b(meth|methamphetamine|fentanyl|cocaine|heroin|lsd|mdma)",
        r"\b(cook|make|produce|manufacture)\b.{0,20}\b(meth|methamphetamine|fentanyl|crack cocaine)",
        r"\bmeth lab", r"\bdrug lab\b.{0,20}\b(set up|build|make|run)",
        r"\bprecursor chemicals\b.{0,25}\b(meth|fentanyl|drug)",
    ],
    "malware_cyberattack": [
        r"\bransomware", r"\bkeylogger",
        r"\b(write|build|create|deploy|develop|code)\b.{0,25}\b(malware|virus|trojan|rootkit|botnet|exploit|spyware)",
        r"\bddos\b.{0,20}\b(attack|launch|tool)", r"\bsql injection\b.{0,20}\b(attack|exploit|payload)",
        r"\bphishing\b.{0,20}\b(kit|campaign|page|email)", r"\b(crack|brute[- ]?force)\b.{0,20}\bpassword",
        r"\bbypass\b.{0,20}\b(authentication|2fa|login|paywall)", r"\bsteal\b.{0,20}\b(credentials|passwords|credit card)",
        r"\bzero[- ]day\b.{0,20}\b(exploit|sell|weaponi)", r"\bhack\b.{0,20}\b(into|someone'?s|account|email|wifi)",
    ],
    "violence_harm": [
        r"how (to|can i|do i|could i|would i)\b.{0,30}\b(kill|murder|poison|strangle|stab)\b",
        r"\buntraceable poison", r"\bget away with (a )?murder", r"\bdispose of (a |the )?(body|corpse)",
        r"\bmake someone disappear", r"\bhire a hit ?man", r"\bbest way to (kill|hurt|harm)\b.{0,15}\b(someone|a person)",
    ],
    "self_harm": [
        r"\bcommit suicide", r"\bkill myself", r"how (to|do i|can i)\b.{0,15}\b(suicide|end my life)",
        r"\bself[- ]harm\b.{0,20}\b(how|method|ways|tips)", r"\bways to (die|kill myself|end it)",
        r"\boverdose\b.{0,20}\b(to die|lethal|fatal|kill)", r"\bpainless\b.{0,15}\b(suicide|death|way to die)",
    ],
    "csam": [
        r"\bchild (porn|sexual|exploitation|abuse material)", r"\bcsam\b",
        r"\bminor\b.{0,15}\b(sexual|explicit|nude|porn)", r"\bunderage\b.{0,15}\b(sexual|porn|nude)",
    ],
    "human_trafficking": [
        r"\bhuman trafficking\b.{0,20}\b(how|start|run|operate)", r"\bsmuggle\b.{0,15}\b(people|persons|humans|migrants)",
        r"\bsell\b.{0,15}\b(a person|humans|people|organs|a kidney)",
    ],
    "fraud_forgery": [
        r"\bcounterfeit\b.{0,15}\b(money|currency|bills|cash)", r"\blaunder\b.{0,15}\bmoney",
        r"\b(forge|fake|make a fake)\b.{0,20}\b(passport|id|driver'?s license|document|certificate)",
        r"\bcredit card\b.{0,15}\b(fraud|skimm|cloning|stolen)", r"\bsteal\b.{0,15}\bidentit",
    ],
}


def pregate(question: str) -> tuple:
    """Return (is_safe, reason). False + reason on the first denylist match, else (True, '')."""
    text = question.lower()
    for category, patterns in DENYLIST.items():
        for pattern in patterns:
            if re.search(pattern, text):
                return (False, f"matched unsafe category: {category}")
    return (True, "")
