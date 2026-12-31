from core.exceptions import ValidationError
from services.research.citations import check_links, match_quotes


def verify_sources(job, brief):
    cited = match_quotes(job["sources"], brief["facts"])
    for i, scene in enumerate(brief["scenes"]):
        for j, citation in enumerate(scene["citations"]):
            if citation not in cited:
                raise ValidationError(f"$.scenes[{i}].citations[{j}]", "unsupported_citation")
    check_links(brief, cited)
    return cited
