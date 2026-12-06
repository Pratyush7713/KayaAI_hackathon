"""The requirement extractor must only report what the document states."""

from procureai.document_processing.requirement_extractor import extract_requirement_from_file


def test_sample_spec_extracts_all_parameters():
    r = extract_requirement_from_file("data/sample/requirements/switch_spec.txt")
    assert set(r.specifications) == {"voltage", "current_rating", "poles", "breaking_capacity"}
    assert r.quantity == 100 and r.delivery_deadline_days == 30
    assert r.required_certifications == ["IEC 60947"]
    for sp in r.specifications.values():
        assert sp.value.evidence and sp.value.evidence.page == 1


def test_other_product_is_not_defaulted_to_switch(tmp_path):
    p = tmp_path / "ups.txt"
    p.write_text("Item: Modular UPS 500 kVA\nQuantity: 4 units\nStandard: IEC 62040-3\n")
    r = extract_requirement_from_file(str(p))
    assert r.product == "Modular UPS 500 kVA"
    assert r.product_category == "ups"
    assert r.required_certifications == ["IEC 62040-3"]


def test_vague_document_needs_confirmation_and_invents_nothing(tmp_path):
    p = tmp_path / "vague.txt"
    p.write_text("Please quote for the attached.\n")
    r = extract_requirement_from_file(str(p))
    assert r.human_confirmation_required
    assert r.specifications == {} and r.product_category is None and r.delivery_location is None
