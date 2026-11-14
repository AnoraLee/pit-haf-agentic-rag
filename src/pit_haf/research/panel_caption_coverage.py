"""Registered geometry-caption variant; callbacks cannot be supplied through config or CLI."""

from pathlib import Path

from pit_haf.data import panel_caption_pages, pdf_tables_v11
from pit_haf.research import preparation_comparison as engine

VARIANT = engine.Variant(
    protocol="panel_caption_preparation_v0.1",
    namespace="panel-caption-coverage",
    profile="configs/panel_caption_coverage_v0_1.json",
    baseline_metadata="data/development/qualified-tables-v0.1/manifest.json",
    policy=panel_caption_pages,
    wrapper=Path(__file__),
    parser=pdf_tables_v11,
    dependencies=(pdf_tables_v11.POLICY,),
)


def build(root, config_bytes=None, *, test_fixture=False):
    return engine.build(root, VARIANT, config_bytes, test_fixture=test_fixture)


def replay(root, folder, *, test_fixture=False):
    return engine.replay(root, VARIANT, folder, test_fixture=test_fixture)


if __name__ == "__main__":
    engine.main(VARIANT)
