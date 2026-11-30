"""Inventory components and collect license notices from release inputs."""

from __future__ import annotations

from email import message_from_bytes
from importlib.metadata import distributions
import json
from pathlib import Path
from urllib.parse import quote

from release_plan import read_json, write_json


def component(name: str, version: str, ecosystem: str, license_name: str = "") -> dict:
    package = {"type": "application" if name.startswith("mana-agent") else "library",
               "name": name, "version": version, "purl": f"pkg:{ecosystem}/{quote(name, safe='/')}@{quote(version)}"}
    if license_name and len(license_name) < 200 and "\n" not in license_name:
        package["licenses"] = [{"license": {"name": license_name}}]
    return package


def notice_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.name.lower().startswith(
        ("license", "licence", "copying", "notice", "authors"),
    )


def add_notices(notices: dict, label: str, paths) -> None:
    for path in sorted(set(paths)):
        if notice_file(path):
            content = path.read_text(encoding="utf-8", errors="replace").strip()
            if content:
                notices.setdefault(label, set()).add(content)


def python_components(runtime: Path) -> tuple[list[dict], dict]:
    components = []
    notices: dict[str, set[str]] = {}
    for name in ("site-packages", "dist-packages"):
        for site in runtime.rglob(name):
            for dist in distributions(path=[str(site)]):
                package_name = dist.metadata["Name"]
                license_name = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
                components.append(component(package_name, dist.version, "pypi", license_name))
                label = f"{package_name} {dist.version}"
                if license_name:
                    notices.setdefault(label, set()).add(license_name)
                files = (dist.locate_file(entry) for entry in (dist.files or ())
                         if not entry.is_absolute() and ".." not in entry.parts)
                add_notices(notices, label, files)
    add_notices(notices, "CPython", (path for path in runtime.iterdir() if path.name != "LICENSE.OpenSSL.txt"))
    return components, notices


def runtime_components(runtime: Path, metadata: dict) -> tuple[list[dict], dict]:
    components, notices = python_components(runtime)
    components.append(component("cpython", metadata["python_version"], "generic", "Python Software Foundation License"))
    if native := metadata.get("native_cryptography"):
        components.append(component("openssl", native["openssl_version"], "generic", "Apache-2.0"))
        add_notices(notices, f"OpenSSL {native['openssl_version']}", (runtime / "LICENSE.OpenSSL.txt",))
    return components, notices


def desktop_components(app: Path, unpacked: Path, notices: dict) -> list[dict]:
    lock = read_json(app / "package-lock.json")
    dependencies = []
    for relative, entry in lock["packages"].items():
        directory = app / relative
        if not relative.startswith("node_modules/") or entry.get("dev") or not (directory / "package.json").is_file():
            continue
        if not directory.resolve().is_relative_to((app / "node_modules").resolve()):
            raise ValueError(f"Installed npm component escapes the dependency directory: {relative}")
        installed = read_json(directory / "package.json")
        if installed["version"] != entry["version"]:
            raise ValueError(f"Installed npm component differs from lockfile: {relative}")
        name, version = installed["name"], installed["version"]
        license_name = installed.get("license") or ""
        if isinstance(license_name, dict):
            license_name = license_name.get("type", "")
        dependencies.append(component(name, version, "npm", license_name))
        label = f"{name} {version}"
        if license_name:
            notices.setdefault(label, set()).add(license_name)
        add_notices(notices, label, directory.iterdir())
    electron_version = lock["packages"]["node_modules/electron"]["version"]
    dependencies.append(component("electron", electron_version, "npm", "MIT"))
    files = [path for path in unpacked.rglob("LICENSE*")
             if path.name.startswith("LICENSE") and ("electron" in path.name.lower() or "chromium" in path.name.lower())]
    add_notices(notices, f"Electron {electron_version} and Chromium", files)
    if not notices.get(f"Electron {electron_version} and Chromium"):
        raise ValueError("Missing Electron and Chromium license notices in packaged Desktop")
    return dependencies


def write_supply_chain(output: Path, label: str, main: dict, components: list[dict], notices: dict) -> None:
    unique = {package["purl"]: package for package in components}
    write_json(output / f"{label}.cdx.json", {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"component": main}, "components": [unique[purl] for purl in sorted(unique)],
    })
    sections = [f"# Third-party notices for {label}"]
    for name, content in sorted(notices.items()):
        sections.append(f"## {name}\n\n" + "\n\n".join(sorted(content)))
    (output / f"{label}-notices.txt").write_text("\n\n".join(sections) + "\n", encoding="utf-8")


def core_supply_chain(output: Path, version: str, raw_metadata: bytes, license_file: Path) -> None:
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    metadata = message_from_bytes(raw_metadata)
    main = component("mana-agent", version, "pypi", "MIT")
    declared = {}
    for text in sorted(metadata.get_all("Requires-Dist", [])):
        name = canonicalize_name(Requirement(text).name)
        dependency = declared.setdefault(name, {"type": "library", "name": name, "purl": f"pkg:pypi/{name}",
                                                "properties": []})
        dependency["properties"].append({"name": "mana-agent:requires-dist", "value": text})
    notices: dict[str, set[str]] = {}
    add_notices(notices, "Mana-Agent", (license_file,))
    write_supply_chain(output, "core", main, list(declared.values()), notices)
