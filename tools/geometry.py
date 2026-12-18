def ee_position(spout, rotation, offset):
    if any(len(vector) != 3 for vector in (spout, rotation, offset, *rotation)):
        raise ValueError("expected 3D vectors and 3x3 rotation")
    return [s - sum(a * b for a, b in zip(row, offset))
            for s, row in zip(spout, rotation)]
