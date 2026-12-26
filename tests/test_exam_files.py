from bellproof import exam


def test_the_real_exam_files_are_sound():
    claims = exam.load_claims()
    assert len(claims) >= 60
    assert all(set(c) == {"id", "repo", "claim", "half"} for c in claims)  # no hidden answers
    halves = [c["half"] for c in claims]
    assert abs(halves.count("practice") - halves.count("locked")) <= 4
