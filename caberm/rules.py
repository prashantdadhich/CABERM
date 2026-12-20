from .core import Rule

def _r1(v):
    if v.get("income_verified") is True:
        return "eligible", ["R1.income_verified"]
    return "ineligible", ["R1.income_not_verified"]

R1 = Rule(version="R1", required=("income_verified",), fn=_r1, program_id="SYNTH-B")
