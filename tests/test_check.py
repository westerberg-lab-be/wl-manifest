# tests/test_check.py
from __future__ import annotations

import pathlib

import pytest

from wl_manifest.check import CheckFinding, check_file, check_mapping, has_errors

GOOD = {
    "schema": 1,
    "slug": "wl-example",
    # The brief's own fixture (and the adoption plan it's drawn from) uses
    # "library" here, but PackageClass in models.py has never included that
    # value — only device/pipeline/application/resource/playbook/experiment/
    # coordination are accepted (see wl_manifest/models.py). Adding
    # "library" to the schema is out of this task's scope (models.py is not
    # in Task 1's file list), so this fixture uses a class that is actually
    # valid today; the choice of *which* valid class is otherwise arbitrary.
    "class": "resource",
    "lifecycle": "active",
    "visibility": "private",
    "remote": "git@github.com:example/wl-example.git",
    "summary": "An example package.",
    "runs_on": ["dws", "serv/preproc"],
    "builds_on": ["dws"],
    "third_party": [{"name": "kilosort", "constraint": ">=4.0", "why": "spec §6"}],
    "status": {"phase": "building", "describes": "abc123"},
}


def codes(findings: list[CheckFinding]) -> list[str]:
    return [f.code for f in findings]


def test_a_good_manifest_produces_no_findings():
    assert check_mapping(GOOD) == []


def test_c002_reports_each_missing_required_field_without_raising():
    findings = check_mapping({"schema": 1, "slug": "wl-x"})
    assert "C002" in codes(findings)
    assert all(f.level == "error" for f in findings if f.code == "C002")


def test_c003_names_the_dependency_that_pins_without_a_reason():
    bad = {**GOOD, "third_party": [{"name": "kilosort", "constraint": ">=4.0"}]}
    findings = check_mapping(bad)
    assert "C003" in codes(findings)
    assert "kilosort" in " ".join(f.message for f in findings)


def test_c003_does_not_suppress_the_rest_of_the_manifest():
    """The blast-radius regression: one bad dep must not lose the manifest."""
    bad = {**GOOD, "third_party": [{"name": "kilosort", "constraint": ">=4.0"}],
           "runs_on": ["not-a-class"]}
    findings = check_mapping(bad)
    assert "C003" in codes(findings)
    assert "C004" in codes(findings)  # still checked, not short-circuited


def test_c004_reports_unknown_and_malformed_selectors():
    findings = check_mapping({**GOOD, "runs_on": ["dwss", "rig/", "serv/preproc"]})
    assert codes(findings).count("C004") == 2


def test_c005_rejects_a_lifecycle_that_implies_no_repository():
    findings = check_mapping({**GOOD, "lifecycle": "named"})
    assert "C005" in codes(findings)


def test_c006_reports_unknown_keys_as_notes_not_errors():
    findings = check_mapping({**GOOD, "quantum_flux": 7})
    note = next(f for f in findings if f.code == "C006")
    assert note.level == "note"
    assert "quantum_flux" in note.message
    assert not has_errors(findings)


def test_c006_is_not_suppressed_by_an_unrelated_c002():
    """Forward tolerance regression: a manifest can fail validation for one
    reason (a missing `summary`) and still need its unknown key surfaced —
    that is exactly the later-schema case C006 exists for, and it must not
    depend on the rest of the manifest validating cleanly first."""
    bad = {k: v for k, v in GOOD.items() if k != "summary"}
    bad["quantum_flux"] = 7
    findings = check_mapping(bad)
    assert "C002" in codes(findings)
    assert "C006" in codes(findings)


def test_c006_stringifies_non_string_keys_without_raising():
    """YAML 1.1's implicit typing (the 'Norway problem') means a top-level
    key is not always a string: a bare `on`/`off`/`yes`/`no`/`true`/`false`
    resolves to a bool, and a bare digit key to an int. Both are genuinely
    unknown keys and must be named in the C006 note rather than crashing
    `sorted()`/`.join()` on a mixed-type set."""
    bad = {**GOOD, True: "something", 7: "seven"}
    findings = check_mapping(bad)
    note = next(f for f in findings if f.code == "C006")
    assert "True" in note.message
    assert "7" in note.message


def test_c007_notes_a_missing_status():
    findings = check_mapping({k: v for k, v in GOOD.items() if k != "status"})
    assert "C007" in codes(findings)
    assert not has_errors(findings)


def test_c001_on_unparseable_yaml(tmp_path: pathlib.Path):
    p = tmp_path / "wl.yaml"
    p.write_text("key: [unclosed\n")
    findings = check_file(p)
    assert codes(findings) == ["C001"]


def test_c001_when_the_top_level_is_not_a_mapping(tmp_path: pathlib.Path):
    p = tmp_path / "wl.yaml"
    p.write_text("- just\n- a list\n")
    assert codes(check_file(p)) == ["C001"]


def test_c001_on_invalid_utf8(tmp_path: pathlib.Path):
    """Never-raises regression: `Path.read_text` raises `UnicodeDecodeError`
    on bad bytes, which is a `ValueError` and not an `OSError` — a narrower
    except clause here would let this one case through as a traceback
    instead of a finding."""
    p = tmp_path / "wl.yaml"
    p.write_bytes(b"key: \xff\xfe")
    findings = check_file(p)
    assert codes(findings) == ["C001"]


def test_c006_survives_yaml_implicit_typing_through_check_file(tmp_path: pathlib.Path):
    """The path a repository actually hits: PyYAML resolves a bare `on:`
    key to a boolean, not a string, before check_mapping ever sees it. This
    must still surface as a C006 note, not a traceback."""
    p = tmp_path / "wl.yaml"
    p.write_text(
        "schema: 1\n"
        "slug: wl-example\n"
        "class: resource\n"
        "lifecycle: active\n"
        "visibility: private\n"
        "remote: git@github.com:example/wl-example.git\n"
        "summary: An example package.\n"
        "on: something\n"
    )
    findings = check_file(p)
    note = next(f for f in findings if f.code == "C006")
    assert "True" in note.message


def test_check_file_reads_a_good_manifest(tmp_path: pathlib.Path):
    import yaml
    p = tmp_path / "wl.yaml"
    p.write_text(yaml.safe_dump(GOOD))
    assert check_file(p) == []


def test_check_never_raises_on_arbitrary_junk():
    for junk in [{}, {"schema": "not-an-int"}, {"third_party": "not-a-list"},
                 {"runs_on": 3}, {"status": "not-a-mapping"}]:
        assert isinstance(check_mapping(junk), list)




# --- C008: a lab dependency pinned without a reason -------------------------

def test_c008_names_the_package_pinned_without_a_reason():
    bad = {**GOOD, "requires": [{"name": "wl-sync", "pinned_at": "abc1234"}]}
    findings = check_mapping(bad)
    c008 = [f for f in findings if f.code == "C008"]
    assert len(c008) == 1
    assert c008[0].level == "error"
    assert "wl-sync" in c008[0].message and "abc1234" in c008[0].message


def test_c008_is_silent_when_the_pin_is_explained():
    ok = {**GOOD, "requires": [
        {"name": "wl-sync", "pinned_at": "abc1234", "why": "owns the log format"},
    ]}
    assert "C008" not in [f.code for f in check_mapping(ok)]


def test_c008_is_silent_on_an_unpinned_dependency():
    """An unpinned edge is a fact, not a fault."""
    assert "C008" not in [f.code for f in check_mapping({**GOOD, "requires": [{"name": "wl-style"}]})]


def test_c008_reports_every_offender_not_just_the_first():
    bad = {**GOOD, "requires": [
        {"name": "wl-sync", "pinned_at": "aaa"},
        {"name": "wl-style", "pinned_at": "bbb"},
    ]}
    assert [f.code for f in check_mapping(bad)].count("C008") == 2


def test_c008_survives_requires_being_junk():
    """The never-raises invariant reaches the new rule."""
    for junk in ["not-a-list", 3, None, [None], ["a string"], [{"no_name": 1, "pinned_at": "x"}]]:
        assert isinstance(check_mapping({**GOOD, "requires": junk}), list)


# --- C009-C012: the `publishes` and `consumes` rules -----------------------

ART_GOOD = {
    **GOOD,
    "publishes": [{
        "name": "session-manifest", "kind": "json-schema",
        "at": "docs/schemas/session_manifest.json", "stability": "stable",
        "what": "One record per session.",
    }],
}


def test_c009_reports_a_declared_path_that_is_not_there(tmp_path):
    findings = check_mapping(ART_GOOD, root=tmp_path)
    c009 = [f for f in findings if f.code == "C009"]
    assert len(c009) == 1 and c009[0].level == "error"
    assert "session_manifest.json" in c009[0].message


def test_c009_is_silent_when_the_file_exists(tmp_path):
    p = tmp_path / "docs" / "schemas"
    p.mkdir(parents=True)
    (p / "session_manifest.json").write_text("{}")
    assert "C009" not in [f.code for f in check_mapping(ART_GOOD, root=tmp_path)]


def test_c009_is_skipped_without_a_root():
    """check_mapping stays pure when no directory is given."""
    assert "C009" not in [f.code for f in check_mapping(ART_GOOD)]


def test_c009_does_not_check_a_runtime_description(tmp_path):
    data = {**GOOD, "publishes": [{
        "name": "nwb-session", "kind": "nwb", "stability": "planned",
        "at": "<runtime — the archive path in the session manifest>",
        "what": "Aligned streams.",
    }]}
    assert "C009" not in [f.code for f in check_mapping(data, root=tmp_path)]


def test_c009_does_not_check_an_absolute_path(tmp_path):
    data = {**GOOD, "publishes": [{
        "name": "x", "kind": "nwb", "stability": "stable",
        "at": "/data/sessions", "what": "y",
    }]}
    assert "C009" not in [f.code for f in check_mapping(data, root=tmp_path)]


def test_c009_reports_a_path_that_escapes_the_package(tmp_path):
    """Not absolute, no `<` -- ../wl-preproc/... looks repo-relative by
    `_looks_repo_relative`'s own rule. It is not: it reads a sibling
    package. The file genuinely exists one directory up, mirroring the
    coordinator's own reproduction, so a plain existence check would stay
    silent -- only a containment check catches this."""
    root = tmp_path / "wl-manifest"
    root.mkdir()
    sibling = tmp_path / "wl-preproc" / "docs" / "schemas"
    sibling.mkdir(parents=True)
    (sibling / "session_manifest.json").write_text("{}")
    data = {**GOOD, "publishes": [{
        "name": "x", "kind": "json-schema", "stability": "stable",
        "at": "../wl-preproc/docs/schemas/session_manifest.json", "what": "y",
    }]}
    findings = check_mapping(data, root=root)
    c009 = [f for f in findings if f.code == "C009"]
    assert len(c009) == 1
    assert "outside" in c009[0].message


def test_c009_permits_a_dotdot_that_stays_inside_the_package(tmp_path):
    """`docs/../docs/schemas/x.json` normalizes to a path still under
    `root`. The escape check must not punish a `..` that never actually
    leaves the package, only one that does."""
    p = tmp_path / "docs" / "schemas"
    p.mkdir(parents=True)
    (p / "x.json").write_text("{}")
    data = {**GOOD, "publishes": [{
        "name": "x", "kind": "json-schema", "stability": "stable",
        "at": "docs/../docs/schemas/x.json", "what": "y",
    }]}
    assert "C009" not in [f.code for f in check_mapping(data, root=tmp_path)]


def test_c009_still_skips_an_absolute_path_that_also_contains_dotdot(tmp_path):
    """The absolute-path exemption must short-circuit before the escape
    check ever runs: an absolute path is out of C009's scope entirely, not
    merely a path that happens not to escape."""
    data = {**GOOD, "publishes": [{
        "name": "x", "kind": "nwb", "stability": "stable",
        "at": "/../etc/passwd", "what": "y",
    }]}
    assert "C009" not in [f.code for f in check_mapping(data, root=tmp_path)]


def test_c010_reports_an_artifact_with_no_prose():
    data = {**GOOD, "publishes": [
        {"name": "x", "kind": "json-schema", "stability": "stable"},
    ]}
    c010 = [f for f in check_mapping(data) if f.code == "C010"]
    assert len(c010) == 1 and "x" in c010[0].message


def test_c011_reports_an_unknown_stability():
    data = {**GOOD, "publishes": [
        {"name": "x", "kind": "k", "stability": "eventually", "what": "w"},
    ]}
    c011 = [f for f in check_mapping(data) if f.code == "C011"]
    assert len(c011) == 1
    assert "eventually" in c011[0].message


def test_c011_reports_a_missing_stability():
    data = {**GOOD, "publishes": [{"name": "x", "kind": "k", "what": "w"}]}
    assert "C011" in [f.code for f in check_mapping(data)]


def test_c012_reports_owning_and_consuming_one_artifact():
    data = {**GOOD,
            "publishes": [{"name": "x", "kind": "k", "stability": "stable",
                           "what": "w"}],
            "consumes": [{"name": "x"}]}
    c012 = [f for f in check_mapping(data) if f.code == "C012"]
    assert len(c012) == 1 and "x" in c012[0].message


def test_c012_permits_consuming_an_artifact_this_package_only_mirrors():
    """wl-preproc mirrors syncbox-log-header and also reads sync box logs."""
    data = {**GOOD,
            "publishes": [{"name": "x", "kind": "k", "stability": "stable",
                           "what": "w", "mirrors": "wl-sync"}],
            "consumes": [{"name": "x"}]}
    assert "C012" not in [f.code for f in check_mapping(data)]


def test_the_new_rules_never_raise(tmp_path):
    junk = ["x", 3, None, [None], [{}], [{"name": None}], [[1]],
            [{"name": "a", "at": 7}], [{"name": "a", "stability": 3}]]
    for j in junk:
        assert isinstance(check_mapping({**GOOD, "publishes": j}, root=tmp_path), list)
        assert isinstance(check_mapping({**GOOD, "consumes": j}), list)


def test_check_file_supplies_the_package_directory(tmp_path):
    """The path rule must work through the real entry point, not only when a
    test passes root by hand."""
    import yaml
    (tmp_path / "wl.yaml").write_text(yaml.safe_dump(ART_GOOD))
    assert "C009" in [f.code for f in check_file(tmp_path / "wl.yaml")]


SHA = "4638ba8" + "0" * 33  # 40 hex characters


def test_c013_reports_a_learning_that_is_not_there(tmp_path):
    data = {**GOOD, "learnings": [{"at": "docs/lessons.md", "topics": ["pcb"], "what": "x"}]}
    assert "C013" in codes(check_mapping(data, tmp_path))


def test_c013_accepts_a_tool_directory_with_a_trailing_slash(tmp_path):
    (tmp_path / "hardware" / "gen").mkdir(parents=True)
    data = {**GOOD, "tools": [{"name": "kicad-gen", "at": "hardware/gen/", "topics": ["kicad"], "what": "x"}]}
    assert "C013" not in codes(check_mapping(data, tmp_path))


def test_c013_rejects_a_learning_that_is_a_directory(tmp_path):
    (tmp_path / "docs").mkdir()
    data = {**GOOD, "learnings": [{"at": "docs", "topics": ["pcb"], "what": "x"}]}
    assert "C013" in codes(check_mapping(data, tmp_path))


def test_c013_reports_an_at_that_escapes_the_package(tmp_path):
    data = {**GOOD, "tools": [{"name": "t", "at": "../wl-other/tools/t.py", "topics": ["ci"], "what": "x"}]}
    assert "C013" in codes(check_mapping(data, tmp_path))


def test_c013_is_skipped_without_a_root():
    data = {**GOOD, "learnings": [{"at": "docs/lessons.md", "topics": ["pcb"], "what": "x"}]}
    assert "C013" not in codes(check_mapping(data))


def test_c014_reports_a_learning_with_no_what_and_no_topics():
    data = {**GOOD, "learnings": [{"at": "docs/l.md", "topics": []}]}
    assert codes(check_mapping(data)).count("C014") == 2


def test_c014_reports_a_string_where_topics_should_be_a_list():
    data = {**GOOD, "learnings": [{"at": "docs/l.md", "topics": "pcb", "what": "x"}]}
    assert "C014" in codes(check_mapping(data))


def test_c014_reports_a_tool_with_no_name():
    data = {**GOOD, "tools": [{"at": "tools/t.py", "topics": ["ci"], "what": "x"}]}
    assert "C014" in codes(check_mapping(data))


def test_c015_rejects_a_short_sha_and_says_how_to_get_the_full_one():
    tool = {"name": "g", "at": "tools/g.py", "topics": ["mutation"], "what": "x",
            "forked_from": {"package": "wl-xcon", "at": "tools/g.py", "commit": "4638ba8"}}
    f = [f for f in check_mapping({**GOOD, "tools": [tool]}) if f.code == "C015"]
    assert f and "git rev-parse" in f[0].message


def test_c015_accepts_a_full_sha():
    tool = {"name": "g", "at": "tools/g.py", "topics": ["mutation"], "what": "x",
            "forked_from": {"package": "wl-xcon", "at": "tools/g.py", "commit": SHA}}
    assert "C015" not in codes(check_mapping({**GOOD, "tools": [tool]}))


def test_c015_requires_a_why_for_an_unknown_commit():
    tool = {"name": "g", "at": "tools/g.py", "topics": ["mutation"], "what": "x",
            "forked_from": {"package": "wl-xcon", "at": "tools/g.py", "commit": "unknown"}}
    assert "C015" in codes(check_mapping({**GOOD, "tools": [tool]}))
    tool["forked_from"]["why"] = "copied before provenance was recorded"
    assert "C015" not in codes(check_mapping({**GOOD, "tools": [tool]}))


def test_c015_reports_a_forked_from_missing_package_and_at():
    tool = {"name": "g", "at": "tools/g.py", "topics": ["mutation"], "what": "x",
            "forked_from": {"commit": SHA}}
    assert codes(check_mapping({**GOOD, "tools": [tool]})).count("C015") == 2


def test_c016_reports_a_tool_name_used_twice():
    t = {"name": "g", "at": "tools/g.py", "topics": ["ci"], "what": "x"}
    assert "C016" in codes(check_mapping({**GOOD, "tools": [t, dict(t)]}))


def test_the_learnings_rules_never_raise_on_junk(tmp_path):
    for junk in ("docs/x.md", 7, [None], [{"at": 3}], [{"forked_from": "wl-xcon"}]):
        check_mapping({**GOOD, "learnings": junk, "tools": junk}, tmp_path)


def test_learnings_and_tools_are_not_unknown_keys():
    data = {**GOOD, "learnings": [], "tools": []}
    assert "C006" not in codes(check_mapping(data))


def _tool(**over):
    t = {"name": "g", "at": "tools/g.py", "topics": ["ci"], "what": "x"}
    return {**GOOD, "tools": [{**t, **over}]}


def test_c015_a_missing_commit_has_its_own_message():
    f = [f for f in check_mapping(_tool(forked_from={"package": "p", "at": "a"}))
         if f.code == "C015"]
    assert len(f) == 1 and "no `commit`" in f[0].message and "rev-parse" not in f[0].message


def test_c014_a_what_that_is_not_a_string():
    assert "C014" in codes(check_mapping(_tool(what=5)))


def test_c015_a_forked_from_that_is_not_a_mapping():
    assert "C015" in codes(check_mapping(_tool(forked_from="wl-xcon")))


def test_c014_a_non_string_topic():
    assert "C014" in codes(check_mapping(_tool(topics=["ci", 3])))


def test_c015_rejects_an_uppercase_sha():
    ff = {"package": "p", "at": "a", "commit": SHA.upper()}
    assert "C015" in codes(check_mapping(_tool(forked_from=ff)))


# --- final review fixes: A1-A4 ---------------------------------------------


@pytest.mark.parametrize(
    "key,value",
    [
        ("learnings", "docs/x.md"),
        ("learnings", ["docs/x.md"]),
        ("learnings", 7),
        ("tools", ["tools/g.py"]),
        ("tools", {"gen": {"at": "tools/g.py"}}),
    ],
)
def test_c014_a_learnings_or_tools_that_is_not_a_list_of_mappings(key, value):
    f = [f for f in check_mapping({**GOOD, key: value}) if f.code == "C014"]
    assert f and any(key in x.message for x in f)


def test_c014_names_the_item_that_is_not_a_mapping():
    f = [f for f in check_mapping({**GOOD, "learnings": ["docs/x.md"]}) if f.code == "C014"]
    assert any("'docs/x.md' is not a mapping" in x.message for x in f)


def test_c014_a_tools_field_that_is_not_a_list_names_the_required_keys():
    f = [f for f in check_mapping({**GOOD, "tools": 7}) if f.code == "C014"]
    assert any("name, at, topics" in x.message for x in f)


@pytest.mark.parametrize(
    "at",
    ["/Users/x/GitHub/wl-x/docs/l.md", "/", "~/docs/l.md", "<runtime>", "https://example.org/x"],
)
@pytest.mark.parametrize("with_root", [False, True])
def test_c013_an_absolute_or_placeholder_at_is_not_repo_relative(at, with_root, tmp_path):
    root = tmp_path if with_root else None
    learning = {**GOOD, "learnings": [{"at": at, "topics": ["pcb"], "what": "x"}]}
    tool = _tool(at=at)
    for data in (learning, tool):
        f = [f for f in check_mapping(data, root) if f.code == "C013"]
        assert f and any("relative to this repository's root" in x.message for x in f)


@pytest.mark.parametrize("field", ["package", "why"])
def test_c015_a_non_string_package_or_why(field):
    ff = {"package": "p", "at": "a", "commit": "unknown", "why": "w"}
    ff[field] = 5
    assert "C015" in codes(check_mapping(_tool(forked_from=ff)))


def test_c006_a_note_for_an_unknown_key_in_a_tool():
    f = [f for f in check_mapping(_tool(**{"forked-from": {"package": "p"}}))
         if f.code == "C006"]
    assert f and all(x.level == "note" for x in f)
    assert any("forked-from" in x.message and "'g'" in x.message for x in f)


def test_c006_a_note_for_an_unknown_key_in_a_learning():
    data = {**GOOD, "learnings": [{"at": "d.md", "topics": ["a"], "what": "x", "name": "n"}]}
    f = [f for f in check_mapping(data) if f.code == "C006"]
    assert f and f[0].level == "note" and "name" in f[0].message
