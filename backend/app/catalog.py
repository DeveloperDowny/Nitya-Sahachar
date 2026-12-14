"""The shop catalogue for the prototype (a saved local shop: Sharma Medical & Kirana).

In production this is Swiggy Instamart (in cities) or the elder's saved local shop.
"medicine" is a refill of the elder's own daily medicine (the name comes from the elder's record).
"""

ITEMS = {
    "milk": {
        "price": 34,
        "unit": "Amul milk 500 ml",
        "hi": "अमूल दूध",
        "mr": "अमूल दूध",
        "words": ["दूध", "doodh", "dudh", "milk", "अमूल"],
    },
    "bread": {
        "price": 44,
        "unit": "Bread",
        "hi": "ब्रेड",
        "mr": "ब्रेड",
        "words": ["ब्रेड", "bread", "पाव", "पाव रोटी", "डबल रोटी"],
    },
    "atta": {
        "price": 280,
        "unit": "Atta 5 kg",
        "hi": "आटा",
        "mr": "पीठ",
        "words": ["आटा", "आटे", "पीठ", "atta", "gehun", "गेहूं", "गहू"],
    },
    "tea": {
        "price": 120,
        "unit": "Tea 250 g",
        "hi": "चाय पत्ती",
        "mr": "चहा पावडर",
        "words": ["चाय", "चहा", "chai", "tea", "चायपत्ती", "पत्ती"],
    },
    "medicine": {
        "price": 250,
        "unit": "Medicine refill (strip of 30)",
        "hi": "दवाई",
        "mr": "औषध",
        "words": ["दवाई", "दवा", "गोली", "गोलियाँ", "औषध", "गोळी", "गोळ्या", "medicine", "tablet"],
    },
}

APPROVAL_LIMIT = 500
REFILL_TABLETS = 30
