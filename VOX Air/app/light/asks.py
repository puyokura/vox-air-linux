def prompt(ctx, src, who, names=()):
    """What the translator reads: up to six lines of the talk so far, names and how to write them, the line. Must stay as in ft.py, which taught it."""
    c = "\n".join(("Friend: " if w == "F" else "Me: ") + t for w, t in ctx[-6:])
    return (c + "\n\n" if c else "") + ("Names: " + "; ".join(a + " = " + b for a, b in names) + "\n" if names else "") + ("Me, in English: " if who == "M" else "Friend, in Japanese: ") + src + "\n=>"
