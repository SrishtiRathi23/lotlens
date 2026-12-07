"""Simulated listing descriptions (used only when a source has no real description).

The open 2026 data has real VINs, prices and photo counts but no description text, so the
simulator writes one per car from the car's real facts and real features. Length and the
share of features left out are drawn from real CarGurus descriptions (Rebrowser), so
"thin description" and "features not listed" occur at realistic rates. The text never
mentions price, condition, history or a feature the car does not have, and it is labelled
"Simulated" in the UI. With the Kaggle source, real descriptions are used instead.
"""
from __future__ import annotations

import numpy as np

# One or two natural phrasings per feature; every phrase contains a synonym from features.yaml
# (checked by ml/tests/test_describe.py).
FEATURE_PHRASES = {
    "AWD": ["all-wheel drive", "AWD"],
    "4WD": ["four-wheel drive", "4x4 capability"],
    "Sunroof": ["a power sunroof", "a moonroof"],
    "Apple CarPlay": ["Apple CarPlay"],
    "Android Auto": ["Android Auto"],
    "Backup camera": ["a backup camera", "a rearview camera"],
    "Bluetooth": ["Bluetooth hands-free calling", "Bluetooth audio"],
    "Heated seats": ["heated front seats", "heated seats"],
    "Leather seats": ["leather seats", "a leather interior"],
    "Navigation": ["built-in navigation", "a navigation system"],
    "Blind-spot monitoring": ["blind-spot monitoring", "a blind spot warning system"],
    "Adaptive cruise control": ["adaptive cruise control"],
    "Lane keeping assist": ["lane keeping assist", "lane departure warning"],
    "Automatic emergency braking": ["automatic emergency braking", "forward collision warning"],
    "Rear cross-traffic alert": ["rear cross-traffic alert"],
    "Push-button start": ["push-button start", "keyless ignition"],
    "Keyless entry": ["keyless entry", "smart key entry"],
    "Remote start": ["remote start", "remote engine start"],
    "Parking sensors": ["parking sensors", "park assist sensors"],
    "Third-row seating": ["third-row seating", "a third row for extra passengers"],
    "Alloy wheels": ["alloy wheels"],
    "Tow package": ["a tow package", "a trailer hitch"],
    "Multi-zone climate control": ["dual-zone climate control", "automatic climate control"],
    "Automatic high beams": ["automatic high-beam headlights", "auto high-beam headlights"],
    "Turbocharged engine": ["a turbocharged engine", "a turbo engine"],
    "V6 engine": ["a V6 engine", "a six-cylinder engine"],
    "V8 engine": ["a V8 engine", "an eight-cylinder engine"],
    "Hybrid powertrain": ["a hybrid powertrain", "hybrid efficiency"],
    "Electric powertrain": ["an all-electric powertrain", "a fully electric drivetrain"],
    "Diesel engine": ["a diesel engine", "a turbodiesel engine"],
}

INTROS = [
    "This {year} {make} {model}{trim} has {miles} miles{colour}.",
    "For sale at Demo Motors: a {year} {make} {model}{trim} with {miles} miles{colour}.",
    "{year} {make} {model}{trim}, {miles} miles{colour}.",
    "Take a look at this {year} {make} {model}{trim} showing {miles} miles{colour}.",
    "Now available: {year} {make} {model}{trim} with {miles} miles on the odometer{colour}.",
]

SINGLE = ["It comes with {f}.", "It has {f}.", "You also get {f}.", "This one includes {f}.", "Equipped with {f}."]
LISTS = ["Highlights include {fs}.", "Equipment includes {fs}.", "Features: {fs}.", "Key features are {fs}."]

# Neutral dealership sentences: no price, finance, condition, history, warranty or feature claims.
FILLER = [
    "Stop by Demo Motors to see it in person.",
    "Our team can set up a test drive at a time that suits you.",
    "Trade-ins are welcome, and we are happy to look at yours.",
    "Ask us for a walk-around video if you cannot visit right away.",
    "Call, text or message us with any questions about this vehicle.",
    "We are open seven days a week and evenings by appointment.",
    "Our product specialists can walk you through every control and setting.",
    "We can hold the vehicle for a short time while you arrange a visit.",
    "Plenty of customer parking is available at the dealership.",
    "Bring a friend or family member along for the test drive.",
    "We are happy to answer questions by phone before you come in.",
    "Out-of-town buyers can ask about delivery options.",
    "We can send extra photos of any part of the vehicle on request.",
    "Schedule an appointment online and we will have it ready when you arrive.",
    "Our lot is easy to reach from the highway.",
    "Feel free to bring your own mechanic for an inspection.",
    "Each vehicle comes with the paperwork you need to register it.",
    "We aim to make the visit quick and relaxed.",
    "Let us know which features matter most to you and we will show you how they work.",
    "Weekend appointments fill up fast, so reach out early.",
    "We can arrange a longer test drive on request.",
    "Our team speaks with local buyers every day.",
    "Have questions about the trim level? We can compare it with others on the lot.",
    "The vehicle is parked near the front entrance for easy viewing.",
    "We will pair your phone with the infotainment system during your visit.",
    "Our staff can help you compare cargo space and seating with similar models.",
    "Contact us to confirm the vehicle is still available before you visit.",
    "Visit our showroom to see the rest of our used inventory as well.",
    "We take care to answer every message within the same business day.",
    "Ask about setting the seats and mirrors before your test drive.",
    "Come see why shoppers in the area choose Demo Motors.",
    "We can show you around the interior and controls during your visit.",
    "Our team will explain the controls and settings in plain language.",
    "Reach out today and we will find a time that works for you.",
    "We keep our listings up to date, so what you see is what is on the lot.",
    "Directions to the dealership are on our website.",
    "Bring your driver's license for the test drive.",
    "We are glad to help first-time buyers through every step.",
    "Our staff can show you how the driver display and menus are organised.",
    "Thank you for considering Demo Motors.",
]


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def write_description(car: dict, features: list[str], target_words: int, omit: set[str],
                      rng: np.random.Generator, min_words: int = 25, max_words: int = 600) -> str:
    """Write a listing description of about target_words words that mentions every feature
    except those in `omit`. Short targets leave out more features, as short real ones do."""
    target = int(max(min_words, min(max_words, target_words)))
    trim = f" {car['trim']}" if car.get("trim") else ""
    colour = f" in {str(car['colour']).lower()}" if car.get("colour") else ""
    intro = str(rng.choice(INTROS)).format(year=car["year"], make=car["make"], model=car["model"], trim=trim,
                                           miles=f"{int(car['mileage']):,}", colour=colour)
    mention = [f for f in features if f not in omit and f in FEATURE_PHRASES]
    rng.shuffle(mention)
    phrases = [str(rng.choice(FEATURE_PHRASES[f])) for f in mention]

    def compose(n_feats: int, fillers: list[str]) -> str:
        chosen = phrases[:n_feats]
        if not chosen:
            body = []
        elif rng_style < 0.5 or len(chosen) < 3:
            body = [str(SINGLE[i % len(SINGLE)]).format(f=p) for i, p in enumerate(chosen)]
            body = [b[0].upper() + b[1:] for b in body]
        else:
            body = [LISTS[style_pick].format(fs=_join(chosen))]
        return " ".join([intro] + body + fillers)

    rng_style = float(rng.random())
    style_pick = int(rng.integers(len(LISTS)))
    n_feats = len(phrases)
    text = compose(n_feats, [])
    while n_feats > 0 and len(text.split()) > target:   # too long for a short listing: drop features
        n_feats -= 1
        text = compose(n_feats, [])
    order = [str(s) for s in rng.permutation(FILLER)]
    fillers: list[str] = []
    for sentence in order:
        if len(text.split()) >= target:
            break
        fillers.append(sentence)
        text = compose(n_feats, fillers)
    return text
