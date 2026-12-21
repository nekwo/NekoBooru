"""Backend packages only import downwards, and only through each other's door.

The order is docs/backend-package-map.md. Until every package has its folder,
PACKAGES says which one each module belongs to; a module without an entry of its
own belongs to its parent's package.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"

# Lowest first: a package may import itself and the ones before it.
PACKAGES = {
    "core": "core runtime_paths process_wait ai_runtime_link",
    "models": "models",
    "accounts": "accounts",
    "media": "services.media services.video_encode services.preview_encode services.pixiv_ugoira services.pending_uploads",
    "boorus": (
        "services.booru_lookup services.booru_search services.booru_suggest services.site_imports "
        "services.e621_names services.online_image_search routers.booru_search routers.site_imports"
    ),
    "tags": "services.tagging services.danbooru_alias_sync services.entity_tag_cleanup routers.tags",
    "ai": (
        "services.auto_tagger services.auto_tag_jobs services.ai_analysis services.ai_runtime_installer "
        "routers.auto_tags"
    ),
    "library": (
        "services.search services.similarity services.content_md5 routers.posts routers.posts_ai "
        "routers.posts_media routers.posts_optimize routers.pools routers.notes routers.comments"
    ),
    "uploads": (
        "services.fediverse_import services.upload_jobs services.upload_job_runners routers.uploads "
        "routers.uploads_fetch routers.uploads_fediverse routers.upload_jobs"
    ),
    "sync": "services.sync routers.sync",
    "system": (
        "services.app_restart services.data_directory services.runtime_diagnostics services.update_service services.ytdlp_manager "
        "system_tray routers.settings routers.runtime routers.updates"
    ),
    "main": "main startup",
}
ORDER = list(PACKAGES)
PACKAGE_OF = {f"app.{module}": package for package, modules in PACKAGES.items() for module in modules.split()}
# Packages that have their folder, so the rest may import only from their door.
WITH_DOOR = {"core", "models", "accounts"}
# Folders that only hold modules of several packages.
CONTAINERS = {"app", "app.routers", "app.services"}


def package_of(module: str) -> str | None:
    while module:
        if module in PACKAGE_OF:
            return PACKAGE_OF[module]
        module = module.rpartition(".")[0]
    return None


def backend_modules() -> dict[str, Path]:
    modules = {}
    for path in (BACKEND / "app").rglob("*.py"):
        parts = path.relative_to(BACKEND).with_suffix("").parts
        modules[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return modules


def imported_modules(module: str, source: str, is_package: bool, modules) -> set[str]:
    """The app modules this source imports, including inside functions."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names if alias.name.split(".")[0] == "app")
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = module.split(".")
                parent = parts[: len(parts) - node.level + (1 if is_package else 0)]
                base = ".".join(parent + ([node.module] if node.module else []))
            if base.split(".")[0] != "app":
                continue
            for alias in node.names:
                name = f"{base}.{alias.name}"
                found.add(name if name in modules else base)
    return found


class PackageBoundaryTests(unittest.TestCase):
    def test_every_module_belongs_to_a_package(self):
        unplaced = {name for name in backend_modules() if package_of(name) is None} - CONTAINERS
        self.assertEqual(unplaced, set(), "add these to PACKAGES")

    def test_packages_only_import_downwards(self):
        modules = backend_modules()
        upward = set()
        for name, path in modules.items():
            package = package_of(name)
            if package is None:
                continue
            source = path.read_text(encoding="utf-8-sig")
            for target in imported_modules(name, source, path.name == "__init__.py", modules):
                target_package = package_of(target)
                if target_package and ORDER.index(target_package) > ORDER.index(package):
                    upward.add((name, target))
        self.assertEqual(upward, set(), "a lower package imports a higher one")

    def test_packages_are_entered_through_their_door(self):
        modules = backend_modules()
        past_the_door = set()
        for name, path in modules.items():
            source = path.read_text(encoding="utf-8-sig")
            for target in imported_modules(name, source, path.name == "__init__.py", modules):
                _, package, *inside = target.split(".") if target.count(".") else (target, "")
                if package not in WITH_DOOR or not inside or package_of(name) == package:
                    continue
                if name == "app.main" and inside[0] in {"router", "routes"}:
                    continue
                past_the_door.add((name, target))
        self.assertEqual(past_the_door, set(), "import from the package itself, not from a file inside it")


if __name__ == "__main__":
    unittest.main()
