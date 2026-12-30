import re

from .parsing import extract_requirements


def _skill_evidence(resume, skill):
    """Return resume sentences containing a whole-token skill mention."""
    sentences = re.split(r"(?<=[.!?])\\s+|\\n+", resume)
    pattern = re.compile(
        r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])",
        re.IGNORECASE,
    )
    return [sentence.strip() for sentence in sentences if pattern.search(sentence)]


def score(resume, job):
    """Calculate a transparent lexical fit estimate, not a hiring probability."""
    requirements = extract_requirements(job)
    evidence = {
        skill: _skill_evidence(resume, skill)
        for skill in requirements["skills"]
    }
    matched = [skill for skill, snippets in evidence.items() if snippets]
    missing = [skill for skill, snippets in evidence.items() if not snippets]

    total = len(requirements["skills"])
    keyword_match = round(100 * len(matched) / total) if total else 0

    # Keep the score interpretable: identified job skills are the scoring basis.
    # Do not inflate the score with generic word overlap or repeated mentions.
    return {
        "score": keyword_match,
        "keyword_match": keyword_match,
        "skills_match": keyword_match,
        "matched_skills": matched,
        "missing_skills": missing,
        "skill_evidence": {skill: evidence[skill] for skill in matched},
        "suggestions": [
            f"Add a concrete resume example for {skill} only if you have used it."
            for skill in missing[:8]
        ],
        "scoring_method": "Whole-token skill coverage; each detected job skill counts once.",
        "limitations": [
            "This is a lexical estimate, not semantic understanding or an ATS vendor score.",
            "A skill is not verified merely because its name appears in the resume.",
            "The score does not assess seniority, project quality, or hiring probability.",
        ],
    }
