"""Backend packages may only import downwards (docs/backend-package-map.md).

The packages do not exist as folders yet, so PACKAGES says which one each module
belongs to. A module without an entry of its own belongs to its parent's package.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"

# Lowest first: a package may import itself and the ones before it.
PACKAGES = {
    "core": "config runtime_paths database process_wait ai_runtime_link utils services.settings services.backup",
    "models": "models",
    "accounts": "dependencies services.auth services.booru_access routers.auth",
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
        "services.app_restart services.runtime_diagnostics services.update_service services.ytdlp_manager "
        "system_tray routers.settings routers.runtime routers.updates"
    ),
    "main": "main",
}
ORDER = list(PACKAGES)
PACKAGE_OF = {f"app.{module}": package for package, modules in PACKAGES.items() for module in modules.split()}
# Folders that only hold modules of several packages.
CONTAINERS = {"app", "app.routers", "app.services"}

# Upward imports still to fix. Remove a line with its fix; never add one.
KNOWN_UPWARD = {
    ("app.database", "app.models"),
    ("app.database", "app.services.sync"),
    ("app.routers.tags", "app.services.auto_tagger"),
    ("app.services.booru_search", "app.services.tagging"),
    ("app.services.booru_suggest", "app.services.tagging"),
}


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
        self.assertEqual(upward - KNOWN_UPWARD, set(), "a lower package imports a higher one")
        self.assertEqual(KNOWN_UPWARD - upward, set(), "fixed: remove from KNOWN_UPWARD")

    def test_import_scan_sees_relative_and_function_level_imports(self):
        modules = {"app.models", "app.services.sync", "app.services.media"}
        source = "from . import media\ndef f():\n    from ..models import Post\n    from .sync import x\n"
        self.assertEqual(imported_modules("app.services.backup", source, False, modules), modules)
        self.assertEqual(
            imported_modules("app.services", "from .sync import x\n", True, modules), {"app.services.sync"}
        )


if __name__ == "__main__":
    unittest.main()
