import os
from typing import List, Optional

try:
    import yaml
except Exception:
    yaml = None


class SkillsService:
    """Simple skills registry: scans `/skills` and exposes list/search/run.

    This is intentionally conservative: `run` will not execute arbitrary code;
    instead it returns the path to a skill runner (caller may decide how to run).
    """

    def __init__(self, skills_dir: Optional[str] = None):
        self.skills_dir = skills_dir or os.path.join(os.getcwd(), "skills")

    def list(self) -> List[str]:
        if not os.path.isdir(self.skills_dir):
            return []
        return [name for name in os.listdir(self.skills_dir) if os.path.isdir(os.path.join(self.skills_dir, name))]

    def get_skill_meta(self, name: str) -> dict:
        skill_path = os.path.join(self.skills_dir, name)
        meta = {"name": name, "path": skill_path}
        yaml_path = os.path.join(skill_path, "skill.yaml")
        if os.path.exists(yaml_path) and yaml:
            try:
                with open(yaml_path, "r", encoding="utf-8") as f:
                    meta.update(yaml.safe_load(f) or {})
            except Exception:
                pass
        return meta

    def search(self, q: str) -> List[dict]:
        results = []
        for name in self.list():
            meta = self.get_skill_meta(name)
            if q.lower() in name.lower() or q.lower() in str(meta).lower():
                results.append(meta)
        return results

    def run(self, name: str) -> dict:
        """Return a runnable entry for a skill. Does not execute code by default.

        If a `run.py` exists the caller can import/execute it in a controlled sandbox.
        """
        meta = self.get_skill_meta(name)
        run_py = os.path.join(meta.get("path", ""), "run.py")
        if os.path.exists(run_py):
            return {"status": "ok", "runner": run_py}
        return {"status": "not_found", "message": "no run.py for skill"}
