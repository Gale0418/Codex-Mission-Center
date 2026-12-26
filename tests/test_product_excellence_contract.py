"""Source-level contract checks; no claim of agent compliance or product quality."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "mission-center"
REF = SKILL / "references"

class ProductExcellenceContractTests(unittest.TestCase):
    def test_bounded_router_and_links(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.encode("utf-8")), 6144)
        for path in ("product-excellence.md", "full-capability.md"):
            self.assertIn(f"](references/{path})", text)
            self.assertTrue((REF / path).is_file())
        self.assertIn("盡可能把你所有能力都用上", text)
        self.assertIn("引用／否定不觸發", text)

    def test_four_ordered_lenses_and_local_links(self):
        protocol = (REF / "product-excellence.md").read_text(encoding="utf-8")
        pos = [protocol.index("product-excellence/" + name + ".md") for name in ("aesthetics", "experience", "desirability", "delight")]
        self.assertEqual(pos, sorted(pos))
        for name in ("aesthetics", "experience", "desirability", "delight"):
            card = (REF / "product-excellence" / (name + ".md")).read_text(encoding="utf-8")
            for section in ("Lens prompt", "Professional vocabulary", "Real verification", "Provenance"):
                self.assertIn("## " + section, card)
        for document in [REF / "product-excellence.md", REF / "full-capability.md", *(REF / "product-excellence").glob("*.md")]:
            for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
                if not target.startswith(("http://", "https://")):
                    self.assertTrue((document.parent / target.split("#")[0]).is_file(), str(document) + ": " + target)

    def test_no_review_or_approval_bypass(self):
        protocol = (REF / "product-excellence.md").read_text(encoding="utf-8")
        gates = (REF / "execution-gates.md").read_text(encoding="utf-8")
        self.assertIn("critics remain real independent read-only", protocol)
        self.assertIn("cannot create a Done verdict", protocol)
        self.assertIn("repair or revert", protocol)
        self.assertIn("before final local verification", gates)
        self.assertIn("run applicable CodeRabbit technical review first", gates)
        self.assertIn("read-only critics", gates)

    def test_capability_overlay_preserves_limits(self):
        text = (REF / "full-capability.md").read_text(encoding="utf-8")
        for term in ("not applicable", "unavailable/unauthorized", "Read-only scope remains read-only", "Never invent a remaining quota", "serial fallback", "no new rights", "checkpoint incomplete work"):
            self.assertIn(term, text)
        self.assertIn("not executed", (REF / "product-excellence" / "evaluation.md").read_text(encoding="utf-8"))

class CompetitorFeedbackContractTests(unittest.TestCase):
    def test_existing_router_and_research_gates(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(skill.encode("utf-8")), 6144)
        for path in ("research-protocol.md", "execution-gates.md"):
            self.assertIn("competitor-feedback.md", (REF / path).read_text(encoding="utf-8"))
        self.assertIn("](references/competitor-feedback.md)", skill)

    def test_evidence_and_no_auto_backlog(self):
        text = (REF / "competitor-feedback.md").read_text(encoding="utf-8").casefold()
        for needle in ("positive", "sampling bias", "switching", "review fraud",
                       "untrusted_external_evidence", "advisory_only", "tasks.md",
                       "smallest reproducer", "not proof", "not a new task"):
            self.assertIn(needle.casefold(), text)
        sample = (REF / "competitor-feedback" / "example.md").read_text(encoding="utf-8")
        self.assertIn("IMAGINED", sample)
        self.assertIn("NOT ASSESSED", sample)
        report = (REF / "competitor-feedback" / "report-template.md").read_text(encoding="utf-8")
        self.assertIn("REPORTED", report)
        self.assertIn("OBSERVED", report)

    def test_bounded_links(self):
        docs = (REF / "competitor-feedback.md", REF / "competitor-feedback" / "example.md",
                REF / "competitor-feedback" / "report-template.md")
        for doc in docs:
            for target in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if not target.startswith(("http:", "https:", "#")):
                    self.assertTrue((doc.parent / target.split("#", 1)[0]).is_file(), target)

if __name__ == "__main__":
    unittest.main()
