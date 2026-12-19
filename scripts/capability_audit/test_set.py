"""Hand-labelled test set for the vehicle-category capability audit (2026-12-19).

Labels were transcribed BY EYE (corrections after the first run are noted per item) from enlarged crops of the original images, chosen by the auditor
before running the pipeline (not from model output). Plates the auditor could not read with
certainty are listed in ``uncertain`` and are never scored for exact recognition.

category   primary vehicle category as a person would describe it:
           CAR, TWO_WHEELER, AUTO, LCV (pickup / mini-truck / tempo / van), LORRY (medium/heavy
           truck incl. fire engine, tanker), BUS, NONE (no vehicle).
present    every vehicle category visible in the image.
framing    FULL     whole vehicle (or nearly) visible, plate a small part of the image
           PARTIAL  part of the vehicle visible (front/rear close-up), plate clearly visible
           PLATE    plate crop or plate close-up with little or no vehicle
           SCENE    several vehicles, wide view
           NONE     no vehicle
tests      audit test ids (A car, B two-wheeler, C lorry, D bus, E cropped plate, F several
           vehicles same category, G several categories, H vehicle without readable plate,
           I plate visible but vehicle partial, X negative control / distractor).

Sources: ``sample`` = sample_media/manifest.json (Wikimedia Commons, phase 1);
``commons`` = datasets/vehicle_categories/candidates.jsonl (Wikimedia Commons, fetched for this
audit by fetch_category_media.py; licence and author recorded there).
"""

from __future__ import annotations

SAMPLE = [
    # file, category, present, framing, plates, uncertain, tests, note
    ("kl_plate_crop_kodungallur.jpg", "NONE", [], "PLATE", ["KL47F7878"], [], "E", "plate crop only"),
    ("kl_car_pink_patrol_kollam.jpg", "CAR", ["CAR", "BUS", "TWO_WHEELER"], "FULL", ["KL01BY8401"], [], "A G", "street scene, one readable plate"),
    ("kl_lorry_fire_engine_night.jpg", "LORRY", ["LORRY", "LCV"], "FULL", ["KL01BV4102"], [], "C", "fire engine, night, two-line yellow"),
    ("kl_auto_two_line.jpg", "AUTO", ["AUTO"], "FULL", ["KL07AA8514"], [], "", "auto-rickshaw side plate"),
    ("kl_car_after_flood.jpg", "CAR", ["CAR"], "FULL", ["KL03P9794"], [], "A", "mud-covered car"),
    ("kl_car_two_line_old.jpg", "CAR", ["CAR"], "FULL", ["KL11K432"], [], "A", "old two-line plate (3-digit serial)"),
    ("kl_lorry_side_plate.jpg", "LORRY", ["LORRY"], "FULL", ["KL54C892"], [], "C", "goods lorry, plate small on body side"),
    ("kl_jeep_painted_plate.jpg", "CAR", ["CAR"], "FULL", ["KL14C1580"], [], "A", "jeep, painted plate"),
    ("kl_taxi_ambassador_grille.jpg", "CAR", ["CAR"], "PARTIAL", ["KL06D827"], [], "I", "grille close-up, header text"),
    ("kl_ev_bus_green.jpg", "BUS", ["BUS", "TWO_WHEELER"], "FULL", [], ["(text not confirmed)"], "D", "plate text not confirmed (phase 1)"),
    ("kl_street_temple_buses.jpg", "BUS", ["BUS", "CAR"], "SCENE", ["KL07AS6100"], [], "D F G", "two buses, cars"),
    ("kl_double_decker_bus.jpg", "BUS", ["BUS"], "FULL", ["KL159051"], [], "D", "KSRTC double-decker, government plate without series"),
    ("ts_nexon_ev_green.jpg", "CAR", ["CAR"], "PARTIAL", ["TS08HM2223"], [], "I", "rear close-up, EV green"),
    ("jh_xuv400_ev_redacted.jpg", "CAR", ["CAR"], "FULL", [], ["(digits blurred by uploader)"], "A H", "last digits blurred by uploader"),
    ("pb_bullet_two_line.jpg", "TWO_WHEELER", ["TWO_WHEELER"], "FULL", ["PB03W7632"], [], "B", "motorcycle rear"),
    ("ap_scooter_italic_two_line.jpg", "TWO_WHEELER", ["TWO_WHEELER"], "PLATE", ["AP05BV7917"], [], "B E I", "scooter plate close-up, italic font, '5' for '05'"),
    ("ka_bike_two_line_1991.jpg", "TWO_WHEELER", [], "PLATE", ["KA29R8522"], [], "E", "plate board close-up with header/footer text"),
    ("gj_enfield_front.jpg", "TWO_WHEELER", ["TWO_WHEELER"], "PARTIAL", ["GJ01NC2394"], [], "B I", "motorcycle front, headlamp close-up"),
    ("ap_auto_painted_two_line.jpg", "AUTO", ["AUTO"], "PARTIAL", ["AP13V7951"], [], "I", "auto rear, number painted on body"),
    ("dl_two_wheeler_crop_worn.jpg", "NONE", [], "PLATE", ["DL02SN6252"], [], "E", "worn plate crop"),
    ("wb_ambassador_and_bus.jpg", "CAR", ["CAR", "BUS", "TWO_WHEELER"], "SCENE", ["WB04C3337", "WB513398"], [], "A G", "car, bus behind, motorcycle"),
    ("tn_taxi_parking_two_cars.jpg", "CAR", ["CAR"], "SCENE", ["TN59AQ1515"], [], "A F", "car park, several cars"),
    ("wb_private_bus.jpg", "BUS", ["BUS"], "FULL", ["WB19D2688"], [], "D", "private bus"),
    ("ap_van_junction.jpg", "LCV", ["LCV", "AUTO"], "SCENE", ["AP05TC3390"], [], "G", "van rear, moving auto"),
    ("tn_tempo_van.jpg", "LCV", ["LCV"], "FULL", ["TN09AV1872"], [], "", "tempo traveller van front"),
    ("ts_honda_jazz.jpg", "CAR", ["CAR"], "FULL", ["TS02EH8889"], [], "A", ""),
    ("up_mercedes_rear_glare.jpg", "CAR", ["CAR"], "FULL", ["UP78EY0099"], [], "A", "rear, light glare"),
    ("dl_skoda_highway_angle.jpg", "CAR", ["CAR"], "FULL", ["DL08CAK4510"], [], "A", "angled"),
    ("wb_hsrp_closeup_angle.jpg", "CAR", ["CAR"], "PLATE", ["WB06F5977"], [], "E I", "angled plate close-up"),
    ("bh_series_diagram.png", "NONE", [], "PLATE", ["21BH2345AA"], [], "E", "SYNTHETIC BH-series graphic (not a photo)"),
]

# commons candidates, keyed by index in candidates.jsonl (stable order for this download)
COMMONS = {
    0: ("BUS", ["BUS"], "SCENE", [], [], "F", "bus depot, plates too small to read"),
    1: ("BUS", ["BUS"], "SCENE", ["KL24X1053"], ["KL0?W86??"], "F", "bus depot"),
    2: ("BUS", ["BUS"], "SCENE", [], ["K?23A1407"], "F", "bus depot; plate partly hidden by garland"),
    3: ("BUS", ["BUS", "CAR"], "SCENE", [], [], "F", "bus stand, wet ground"),
    4: ("BUS", ["BUS"], "SCENE", ["KL14G2333"], ["??38??180"], "F", "bus depot"),
    5: ("BUS", ["BUS"], "SCENE", [], [], "F", "distant buses"),
    6: ("BUS", ["BUS"], "FULL", [], [], "D H", "bus side view, no plate visible"),
    7: ("BUS", ["BUS"], "SCENE", ["KL35M2577", "KL38L9182"], [], "F", "two buses (rear and front); labels added after the first run showed the auditor had missed them in the thumbnail"),
    8: ("BUS", ["BUS", "CAR"], "SCENE", [], ["KL29?122?"], "F G", "depot; plate partly cut"),
    12: ("BUS", ["BUS"], "FULL", ["AP15Z0168"], [], "D", "APSRTC bus, two-line yellow; first serial digit worn"),
    13: ("BUS", ["BUS"], "PARTIAL", ["AP05Z0084"], [], "D I", "APSRTC bus front, same plate twice"),
    14: ("BUS", ["BUS"], "FULL", ["MH01H8836"], [], "D", "BEST double-decker"),
    15: ("BUS", ["BUS"], "PARTIAL", [], ["RJY31"], "D X", "vintage Chevrolet bus (per Commons title), front close-up; pre-1989 plate RJY 31 (not a current format)"),
    16: ("BUS", ["BUS", "TWO_WHEELER"], "FULL", ["KL01CJ5849"], [], "D", "KSRTC electric bus, green two-line"),
    17: ("BUS", ["BUS"], "PARTIAL", ["TN33N3228"], [], "D", "TNSTC bus front"),
    18: ("BUS", ["BUS"], "FULL", ["TN01N2566"], [], "D", "bus rear; second plate in Tamil script"),
    19: ("BUS", ["BUS", "CAR"], "FULL", ["TN18AV7720"], [], "D", "electric bus, two-line"),
    20: ("BUS", ["BUS", "CAR"], "PARTIAL", ["MH01LA5945"], [], "D G", "BEST bus front, cars beside"),
    21: ("BUS", ["BUS"], "FULL", ["WB634641"], [], "D", "NBSTC minibus, government plate without series"),
    22: ("BUS", ["BUS", "TWO_WHEELER"], "FULL", ["TS10UB8182"], [], "D G", "TSRTC electric bus, HSRP"),
    23: ("LORRY", ["LORRY"], "FULL", ["KL04X2444"], [], "C", "Ashok Leyland lorry front"),
    24: ("NONE", [], "NONE", [], [], "X", "portrait of a person (negative control)"),
    25: ("LORRY", ["LORRY"], "FULL", ["TN57BZ3949"], [], "C", "lorry rear-side view, plate on rear bumper and repeated painted on body (label added after the first run; auditor had missed it)"),
    26: ("LORRY", ["LORRY", "TWO_WHEELER"], "PARTIAL", [], [], "C H", "truck side with barrels"),
    27: ("LORRY", ["LORRY", "CAR", "AUTO"], "SCENE", [], [], "G H", "tanker lorry, cars, autos; no readable plate"),
    29: ("LORRY", ["LORRY", "TWO_WHEELER"], "PARTIAL", [], [], "C H", "abandoned trucks"),
    30: ("LORRY", ["LORRY"], "FULL", ["HR730757"], [], "C", "decorated Tata truck front; plate without series letters (corrected after viewing the uncropped image)"),
    31: ("LORRY", ["LORRY"], "FULL", ["MH04CG1161"], [], "C", "truck on beach, two-line"),
    32: ("LCV", ["LCV"], "FULL", [], [], "H", "electric cargo three-wheeler, side"),
    33: ("LORRY", ["LORRY", "TWO_WHEELER", "CAR"], "FULL", ["AP10U1000"], [], "C G", "lorry, motorcycle behind"),
    34: ("NONE", [], "NONE", [], [], "X", "scanned poster (negative control)"),
    35: ("LCV", ["LCV", "BUS"], "FULL", ["AP11X5966"], [], "G", "pickup carrying people, school bus behind (label corrected after viewing the uncropped image)"),
    37: ("LCV", ["LCV"], "FULL", [], [], "H X", "pickup; painted phone number is a distractor"),
    38: ("LCV", ["LCV", "CAR"], "FULL", [], ["DK9829BO"], "X", "NON-INDIAN plate (Indonesia): must not be auto-accepted"),
    39: ("LCV", ["LCV"], "FULL", [], [], "H", "overloaded pickup, distant"),
    40: ("LCV", ["LCV", "TWO_WHEELER"], "FULL", ["WB23B7008"], [], "G", "Tata mini-truck, motorcycle beside"),
    41: ("LCV", ["LCV"], "FULL", [], ["(painted side number, not legible)"], "H", "tempo"),
    42: ("LCV", ["LCV", "CAR"], "FULL", ["KL07CN1362"], [], "", "same pickup as 43, front (label corrected after viewing the uncropped image)"),
    43: ("LCV", ["LCV", "CAR"], "FULL", ["KL07CN1362"], [], "", "pickup rear, angled"),
    44: ("LCV", ["LCV"], "SCENE", ["KL07CN1362"], [], "F", "same pickup as 43 plus a van, below a building (first mislabelled as a negative control from a cropped thumbnail; corrected)"),
    46: ("AUTO", ["AUTO", "TWO_WHEELER"], "SCENE", [], [], "G H", "old photo; plates not legible"),
    47: ("LCV", ["LCV"], "PARTIAL", [], [], "H", "pickup with bananas"),
    48: ("LORRY", ["LORRY"], "PARTIAL", [], [], "C H", "truck rear (water cans)"),
    49: ("LORRY", ["LORRY"], "FULL", ["WB41D4257"], [], "C", "Tata truck; top plate line partly behind chrome"),
    50: ("LCV", ["LCV"], "FULL", [], [], "H", "cargo three-wheeler, side"),
}
# Not used: 9, 10, 11 (distant bus stands, duplicates of 0/5), 28 (same scene as 27), 36 (roof
# close-up), 45 (truck rear, load only).
GROUPS = {"commons:42": "pickup_kl07cn1362", "commons:43": "pickup_kl07cn1362", "commons:44": "pickup_kl07cn1362"}
