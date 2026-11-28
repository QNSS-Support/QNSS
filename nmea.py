"""Small, dependency-free NMEA parser for common SAPOS rover streams."""
from dataclasses import dataclass
@dataclass
class Fix:
    latitude: float
    longitude: float
    ellipsoid_height: float
    quality: int
    satellites: int
    pdop: float
    hdop: float
    utc: str
    accuracy_2d: float = None
    accuracy_height: float = None
    gns_status: str = None
    correction_age: float = None
    station_id: str = None

    @property
    def status(self):
        gga_status = {0: "Kein Fix", 1: "Autonom", 2: "DGPS", 3: "PPS", 4: "RTK Fix",
                      5: "RTK Float", 6: "Koppelnavigation", 7: "Manuell", 8: "Simulator"}.get(
                          self.quality, f"Qualität {self.quality}")
        # A generic GNS autonomous mode must not mask a stronger GGA fix quality.
        rank = {"Kein Fix": 0, "Autonom": 1, "PPS": 2, "Koppelnavigation": 2,
                "Simulator": 2, "Manuell": 2, "Präzise Position": 3,
                "DGPS": 4, "RTK Float": 5, "RTK Fix": 6}
        if self.gns_status and rank.get(self.gns_status, 0) > rank.get(gga_status, 0):
            return self.gns_status
        if (gga_status == "Autonom" and self.correction_age is not None
                and self.station_id):
            return f"Autonom · RTCM-Alter {self.correction_age:.1f} s · Station {self.station_id}"
        return gga_status

    @property
    def quality_rank(self):
        gga_ranks = {0: 0, 1: 1, 2: 4, 3: 2, 4: 6, 5: 5, 6: 2, 7: 1, 8: 1}
        status_ranks = {"Kein Fix": 0, "Autonom": 1, "PPS": 2,
                        "Koppelnavigation": 2, "Simulator": 1, "Manuell": 1,
                        "Präzise Position": 3, "DGPS": 4, "RTK Float": 5,
                        "RTK Fix": 6}
        return max(gga_ranks.get(self.quality, 0),
                   status_ranks.get(self.gns_status, 0))


def _coordinate(raw, hemi, degree_digits):
    if not raw:
        raise ValueError("Leere Koordinate")
    degrees = int(raw[:degree_digits])
    minutes = float(raw[degree_digits:])
    value = degrees + minutes / 60.0
    return -value if hemi in ("S", "W") else value


class NmeaParser:
    def __init__(self):
        self.gga = None
        self.gsa_pdop = None
        self.gsa_hdop = None
        self.gns_status = None
        self.gst_accuracy_2d = None
        self.gst_accuracy_height = None

    def feed(self, line):
        line = line.strip()
        if not line.startswith("$"):
            return None
        try:
            body, checksum = line[1:].split("*", 1)
            calc = 0
            for ch in body:
                calc ^= ord(ch)
            if int(checksum[:2], 16) != calc:
                return None
            f = body.split(",")
            kind = f[0][-3:]
            if kind == "GNS" and len(f) > 6:
                self.gns_status = _gns_status(f[6])
                return None
            if kind == "GSA" and len(f) > 15:
                self.gsa_pdop = float(f[15]) if f[15] else None
                self.gsa_hdop = float(f[16]) if len(f) > 16 and f[16] else None
                return None
            if kind == "GST" and len(f) > 8:
                # GST: latitude, longitude and altitude standard deviations (metres).
                lat_sigma = float(f[6]) if f[6] else None
                lon_sigma = float(f[7]) if f[7] else None
                self.gst_accuracy_2d = ((lat_sigma ** 2 + lon_sigma ** 2) ** 0.5
                                        if lat_sigma is not None and lon_sigma is not None else None)
                self.gst_accuracy_height = float(f[8]) if f[8] else None
                return None
            if kind != "GGA" or len(f) < 12 or not f[2] or not f[4]:
                return None
            # GGA altitude is orthometric (MSL); geoid separation converts it to ellipsoid height.
            msl = float(f[9]) if f[9] else 0.0
            geoid_sep = float(f[11]) if f[11] else 0.0
            correction_age = float(f[13]) if len(f) > 13 and f[13] else None
            station_id = f[14] if len(f) > 14 and f[14] else None
            fix = Fix(_coordinate(f[2], f[3], 2), _coordinate(f[4], f[5], 3), msl + geoid_sep,
                      int(f[6] or 0), int(f[7] or 0), self.gsa_pdop,
                      float(f[8]) if f[8] else self.gsa_hdop, _format_utc(f[1]),
                      self.gst_accuracy_2d, self.gst_accuracy_height, self.gns_status,
                      correction_age, station_id)
            self.gga = fix
            return fix
        except (ValueError, IndexError):
            return None


def _format_utc(raw):
    """Format the NMEA hhmmss.sss UTC field without treating it as a decimal number."""
    if not raw or len(raw) < 6 or not raw[:6].isdigit():
        return ""
    hh, mm, ss = raw[:2], raw[2:4], raw[4:6]
    fraction = raw[6:]
    if fraction.startswith(".") and fraction[1:].isdigit() and fraction[1:].strip("0"):
        return f"{hh}:{mm}:{ss}{fraction} UTC"
    return f"{hh}:{mm}:{ss} UTC"


def _gns_status(mode):
    """Translate the NMEA GNS mode indicator, including multi-constellation modes."""
    modes = set(mode.upper())
    for code, label in (("R", "RTK Fix"), ("F", "RTK Float"), ("D", "DGPS"),
                        ("P", "Präzise Position"), ("A", "Autonom"),
                        ("E", "Koppelnavigation"), ("S", "Simulator"),
                        ("M", "Manuell")):
        if code in modes:
            return label
    return "Kein Fix" if "N" in modes else None
