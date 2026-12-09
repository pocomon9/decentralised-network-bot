import io
import urllib.parse
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw

POSTER_PATH = Path(__file__).resolve().parent.parent / "bot" / "assets" / "launch_poster.jpg"


def get_clean_poster_bytes() -> bytes:
    """Return the original launch poster bytes without QR overlay."""
    if POSTER_PATH.exists():
        return POSTER_PATH.read_bytes()
    return b""


def generate_referral_poster_bytes(referral_link: str, referral_code: str) -> bytes:
    """
    Generate a personalized launch poster with a scannable QR code for the user's
    referral link, overlaid cleanly in the bottom-right corner with a crisp white border.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(referral_link)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#07140e", back_color="#ffffff").convert("RGB")

    if not POSTER_PATH.exists():
        buf = io.BytesIO()
        qr_img.save(buf, format="PNG")
        return buf.getvalue()

    poster = Image.open(POSTER_PATH).convert("RGB")
    pw, ph = poster.size

    qr_size = max(120, int(pw * 0.21))
    qr_img = qr_img.resize((qr_size, qr_size), Image.Resampling.NEAREST)

    pad = 8
    card_w = max(qr_size + pad * 2, 180)
    card_h = qr_size + pad * 2 + 38
    card = Image.new("RGB", (card_w, card_h), "#ffffff")
    qr_x = (card_w - qr_size) // 2
    card.paste(qr_img, (qr_x, pad))

    draw = ImageDraw.Draw(card)
    draw.text((pad, qr_size + pad + 4), f"CODE: {referral_code}", fill="#07140e")
    draw.text((pad, qr_size + pad + 18), "t.me/DecentralisedCommunity_Bot", fill="#07140e")

    margin = max(14, int(pw * 0.025))
    pos = (pw - card_w - margin, ph - card_h - margin)
    poster.paste(card, pos)

    out = io.BytesIO()
    poster.save(out, format="JPEG", quality=92)
    return out.getvalue()


def build_launch_caption(referral_link: str, referral_code: str) -> str:
    return (
        "🌐 <b>DECENTRALISED NETWORK — YOUR CAMPUS. YOUR COMMUNITY. ONE CONNECTED NETWORK.</b>\n\n"
        "Are you interested in building something meaningful at your college?\n"
        "We're building the <b>biggest connection with the biggest decentralised network</b> — "
        "uniting students across colleges, cities, and countries through independent campus communities.\n\n"
        "🚀 Create your own campus community.\n"
        "👥 Build and manage your student team.\n"
        "🌍 Connect with the biggest decentralised student network globally.\n"
        "💸 Unlock <b>earning opportunities</b> through campus projects, bounties, sponsorships &amp; paid tech roles.\n"
        "🏆 Explore hackathons, workshops and competitions.\n"
        "💻 Discover Web3, Blockchain, AI/ML and development opportunities.\n\n"
        "🌱 <i>Independent Communities. Shared Opportunities. Real Earning Potential.</i>\n\n"
        f"<b>Join here:</b> {referral_link}\n"
        f"<b>Referral Code:</b> <code>{referral_code}</code>\n\n"
        "For any query, contact <b>Help &amp; Support</b> inside the bot.\n\n"
        "<i>Tip: Tap Share/Forward on this image (or Save) to post the poster on WhatsApp, Instagram, or LinkedIn.</i>"
    )


def build_short_invite_message(referral_link: str, referral_code: str) -> str:
    return (
        "Hey! We're building something for college students called <b>Decentralised Network</b>. 🌐\n\n"
        "The idea is simple: students create independent communities at their own colleges, "
        "build teams, get the <b>biggest connection with the biggest decentralised network</b>, "
        "and unlock <b>earning opportunities</b>, hackathons, workshops, bounties, and tech opportunities.\n\n"
        "Would you be interested in establishing a community at your college?\n\n"
        f"<b>Join:</b> {referral_link}\n"
        f"<b>Referral Code:</b> <code>{referral_code}</code>\n\n"
        "For any query, contact <b>Help &amp; Support</b> inside the bot."
    )


def build_whatsapp_share_url(referral_link: str, referral_code: str) -> str:
    plain_text = (
        "Hey! We're building something for college students called *Decentralised Network*.\n\n"
        "Students create independent communities at their own colleges, build teams, "
        "get the *biggest connection with the biggest decentralised network*, and unlock "
        "*earning opportunities*, hackathons, workshops, bounties, and tech opportunities.\n\n"
        f"Join here: {referral_link}\n"
        f"Referral Code: {referral_code}\n\n"
        "For any query, contact Help & Support inside the bot."
    )
    return f"https://wa.me/?text={urllib.parse.quote(plain_text)}"
