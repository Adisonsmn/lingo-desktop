"""Tiny offline Indonesian/English detector based on common words."""
import re

_ID = set("""
yang dan di ini itu tidak gak ga nggak enggak saya aku kamu kau dia kita kami mereka anda dengan untuk ada ke dari
akan sudah udah belum bisa apa siapa kenapa mengapa bagaimana gimana dimana mana kapan juga lagi aja saja banget
sangat karena kalau kalo jika tapi tetapi atau pada dalam oleh sebagai lebih masih sedang mau ingin pergi makan
buat bikin sama seperti punya jadi hari ini besok kemarin tolong terima kasih maaf ya dong deh sih kok nih tuh
gue gua lu lo loh kan pun para telah adalah merupakan agar supaya sehingga harus boleh perlu baru baik bagus
""".split())

_EN = set("""
the a an and is are was were be been being to of in on at for with from by this that these those it its i you he she
we they my your his her our their me him us them do does did not no yes can could will would should shall may might
must have has had what who why how where when which there here about just very really so but or if because than then
""".split())

_WORD_RE = re.compile(r"[a-zA-Z']+")


def detect(text: str) -> str:
    """Return 'id' or 'en'."""
    words = [w.lower() for w in _WORD_RE.findall(text)]
    if not words:
        return "en"
    id_score = sum(w in _ID for w in words)
    en_score = sum(w in _EN for w in words)
    # Indonesian affixes are a strong hint when common words are missing.
    id_score += 0.5 * sum(w.startswith(("meng", "meny", "peng", "peny")) or w.endswith(("nya", "kan"))
                          for w in words if len(w) > 5)
    return "id" if id_score > en_score else "en"
