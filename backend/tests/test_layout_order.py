from app.pipeline.layout_stage import order_blocks

WIDTH = 600.0


def block(name, x0, y0, x1, y1):
    return {"name": name, "bbox": [x0, y0, x1, y1]}


def names(blocks):
    return [b["name"] for b in blocks]


def test_centred_heading_above_a_left_aligned_list_keeps_reading_order():
    """Court heading (centred) then the party list (narrow, left): the heading was pushed to the end of the page."""
    blocks = [
        block("court", 180, 40, 420, 60),        # centre 300: falls on the 'right' of the page centre
        block("jurisdiction", 200, 80, 400, 100),
        block("writ", 220, 120, 380, 140),
        block("party1", 60, 180, 300, 260),
        block("party2", 60, 280, 300, 340),
        block("party3", 60, 360, 300, 420),
        block("respondent", 60, 450, 300, 500),
    ]
    ordered, columns = order_blocks(blocks, WIDTH)
    assert names(ordered) == ["court", "jurisdiction", "writ", "party1", "party2", "party3", "respondent"]
    assert columns is False


def test_a_real_two_column_page_still_reads_left_column_first():
    blocks = [
        block("L1", 40, 100, 280, 200), block("R1", 320, 100, 560, 190),
        block("L2", 40, 220, 280, 320), block("R2", 320, 210, 560, 330),
    ]
    ordered, columns = order_blocks(blocks, WIDTH)
    assert names(ordered) == ["L1", "L2", "R1", "R2"]
    assert columns is True


def test_full_width_blocks_still_split_the_page_into_bands():
    blocks = [block("title", 40, 20, 560, 50), block("L1", 40, 100, 280, 200), block("R1", 320, 100, 560, 190),
              block("L2", 40, 220, 280, 320), block("R2", 320, 220, 560, 320), block("footer", 40, 700, 560, 730)]
    ordered, _columns = order_blocks(blocks, WIDTH)
    assert names(ordered) == ["title", "L1", "L2", "R1", "R2", "footer"]
