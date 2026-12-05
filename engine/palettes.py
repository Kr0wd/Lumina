"""Cinema-grade colour palette engine interpolated in OKLCh perceptual colour space.

Provides 36 perceptual palettes (16 three-stop, 20 multi-stop) with Gamma 2.4 lookup table,
shortest hue arc traversal, and sRGB gamut constraint.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import numpy as np

from engine.color import (
    GradientPalette,
)

# Vectorized hardware-calibrated Gamma 2.4 LUT
GAMMA_24_LUT: np.ndarray = np.round(
    (np.arange(256, dtype=np.float64) / 255.0) ** 2.4 * 255.0
).astype(np.uint8)


def hex_to_rgb255(hex_str: str) -> Tuple[int, int, int]:
    """Convert hex string (e.g. '#FF0055' or '050B1A') to tuple of ints in [0, 255]."""
    h = hex_str.lstrip("#")
    if len(h) != 6:
        return (255, 255, 255)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb255_to_hex(r: int, g: int, b: int) -> str:
    """Convert RGB ints in [0, 255] to uppercase hex string."""
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


# 16 Cinema-Grade Palettes specified with their canonical stops
PALETTE_SPECS: List[Dict[str, Any]] = [
    {
        "id": "obsidian_acid",
        "name": "Obsidian & Acid",
        "stops": ["#080808", "#CCFF00", "#8B00FF"],
        "description": "Deep Carbon, Acid Volt, and Electric Violet",
    },
    {
        "id": "tokyo_midnight",
        "name": "Tokyo Midnight",
        "stops": ["#050B1A", "#00F2FF", "#FF0055"],
        "description": "Midnight Navy, Phosphor Cyan, and Neon Magenta",
    },
    {
        "id": "nordic_spruce",
        "name": "Nordic Spruce",
        "stops": ["#011F14", "#00BA75", "#73FFC2"],
        "description": "Abyssal Pine, Rich Emerald, and Mint Frost",
    },
    {
        "id": "bioluminescent_deep",
        "name": "Bioluminescent Deep",
        "stops": ["#000B14", "#009ABA", "#00FFC5"],
        "description": "Deep Trench, Marine Teal, and Biolume Lime",
    },
    {
        "id": "molten_basalt",
        "name": "Molten Basalt",
        "stops": ["#120808", "#FF3C00", "#FFD000"],
        "description": "Cooled Obsidian, Burning Amber, and White-Hot Core",
    },
    {
        "id": "twilight_velvet",
        "name": "Twilight Velvet",
        "stops": ["#1A002C", "#A0006D", "#FFA834"],
        "description": "Imperial Violet, Velvet Orchid, and Golden Dusk",
    },
    {
        "id": "liquid_chrome",
        "name": "Liquid Chrome",
        "stops": ["#000000", "#8A95A5", "#FFFFFF"],
        "description": "True Black, Polished Steel, and Hyper Silver",
    },
    {
        "id": "solar_prominence",
        "name": "Solar Prominence",
        "stops": ["#4A0000", "#FF5100", "#FFF066"],
        "description": "Solar Maroon, Coronal Orange, and Solar Flare",
    },
    {
        "id": "glacial_drift",
        "name": "Glacial Drift",
        "stops": ["#020D1A", "#3A86FF", "#E8F4F8"],
        "description": "Deep Arctic, Glacial Blue, and Frost White",
    },
    {
        "id": "ember_rose",
        "name": "Ember & Rose",
        "stops": ["#1F1616", "#B50038", "#FF6B8B"],
        "description": "Smoked Charcoal, Deep Crimson, and Warm Rose",
    },
    {
        "id": "emerald_terminal",
        "name": "Emerald Terminal",
        "stops": ["#000000", "#00AC3C", "#00FF41"],
        "description": "Pitch Black, Low Forest, and CRT Phosphor",
    },
    {
        "id": "vapor_horizon",
        "name": "Vapor Horizon",
        "stops": ["#20003B", "#FF5E7E", "#00F5D4"],
        "description": "Velvet Purple, Sunset Coral, and Aqua Marine",
    },
    {
        "id": "golden_hour",
        "name": "Golden Hour",
        "stops": ["#2E1C0C", "#D48B28", "#FFD166"],
        "description": "Sepia Shadow, Honey Amber, and Radiant Warmth",
    },
    {
        "id": "starlight_nebula",
        "name": "Starlight Nebula",
        "stops": ["#0B001A", "#7209B7", "#4CC9F0"],
        "description": "Cosmic Void, Pulsar Violet, and Starlight Blue",
    },
    {
        "id": "desert_sirocco",
        "name": "Desert Sirocco",
        "stops": ["#2D1F17", "#BC4749", "#F4A261"],
        "description": "Sand Shadow, Burnt Sienna, and Desert Gold",
    },
    {
        "id": "infrared_heatmap",
        "name": "Infrared Heatmap",
        "stops": ["#000000", "#D90429", "#FFFFFF"],
        "description": "Vacuum, Infrared Red, and Thermal White",
    },
]

# 20 multi-stop gradients (4-6 stops), sampled cyclically across the strip.
PALETTE_SPECS += [
    {"id": i, "name": n, "stops": s, "description": d} for i, n, s, d in (
        ("cyber_synthwave", "Cyber Synthwave", ["#0D0221", "#261447", "#FF2A6D", "#05D9E8", "#D1F7FF"], "Void Indigo, Hot Magenta, Laser Cyan"),
        ("solar_flare", "Solar Flare", ["#2B0000", "#B80000", "#FF4E00", "#FFA200", "#FFF3B0"], "Corona Red through Plasma Orange to White Gold"),
        ("deep_lagoon", "Deep Lagoon", ["#001219", "#007C97", "#0BA8AC", "#94D2BD", "#E9D8A6"], "Abyss, Lagoon Teal, Seafoam, Sandbar"),
        ("acid_rain", "Acid Rain", ["#0B1A00", "#1B4D00", "#7FFF00", "#D4FF00", "#00FFB3"], "Toxic Moss, Chartreuse, Acid Mint"),
        ("sakura_twilight", "Sakura Twilight", ["#1B1032", "#5B2A86", "#C86FC9", "#FFB7C5", "#FFE4EC"], "Dusk Plum, Orchid, Cherry Blossom"),
        ("nordic_boreal", "Nordic Boreal", ["#020B1A", "#0B3D2E", "#00C896", "#7CFFCB", "#8A5CFF"], "Polar Night, Aurora Green, Boreal Violet"),
        ("hyper_pop", "Hyper Pop", ["#FF00A8", "#FFE600", "#00F0FF", "#7A00FF"], "Bubblegum, Highlighter, Ice Cyan, Grape"),
        ("magma_chamber", "Magma Chamber", ["#0A0000", "#4A0404", "#C1121F", "#FF6B00", "#FFD60A"], "Basalt, Magma Red, Lava Orange, Sulphur"),
        ("retrowave_horizon", "Retrowave Horizon", ["#10002B", "#3C096C", "#FF006E", "#FB5607", "#FFBE0B"], "Grid Night, Neon Rose, Sunset Orange, Sun Gold"),
        ("glacial_shimmer", "Glacial Shimmer", ["#031926", "#1B4965", "#5FA8D3", "#CAE9FF", "#FFFFFF"], "Crevasse Blue to Ice Glint"),
        ("venice_carnival", "Venice Carnival", ["#3A0CA3", "#7209B7", "#F72585", "#FFB703", "#06D6A0"], "Royal Violet, Mask Magenta, Gilt, Jade"),
        ("quantum_matrix", "Quantum Matrix", ["#000A06", "#003B1F", "#00FF9C", "#00B3FF", "#E0FFF4"], "Terminal Black, Qubit Green, Photon Blue"),
        ("supernova_dust", "Supernova Dust", ["#0B0014", "#3F0071", "#FB2576", "#FFB86F", "#FFF5E1"], "Deep Space, Nebula Purple, Shock Pink, Stardust"),
        ("eucalyptus_mist", "Eucalyptus Mist", ["#0E1F1A", "#38715D", "#74AD93", "#B7D7C6", "#EEF5EF"], "Forest Floor, Eucalyptus, Morning Mist"),
        ("tokyo_neo_noir", "Tokyo Neo-Noir", ["#05050A", "#50508D", "#1957A1", "#E94560", "#00E1FF"], "Rain Black, Alley Navy, Sign Red, Neon Cyan"),
        ("desert_bloom", "Desert Bloom", ["#3D1E0F", "#A4442C", "#E07A5F", "#F2CC8F", "#81B29A"], "Clay, Terracotta, Cactus Flower, Sage"),
        ("prismatic_core", "Prismatic Core", ["#FF0040", "#FF8C00", "#FFEE00", "#00FF6A", "#00A2FF", "#8C00FF"], "Full-spectrum prism"),
        ("vampire_sunset", "Vampire Sunset", ["#0A0004", "#76001F", "#A5002C", "#E8432E", "#FF9E6D"], "Crypt Black, Oxblood, Blood Orange, Last Light"),
        ("electric_citrus", "Electric Citrus", ["#003D1F", "#00C853", "#C6FF00", "#FFEA00", "#FF6D00"], "Lime Leaf, Volt Lime, Lemon, Tangerine"),
        ("opal_essence", "Opal Essence", ["#F0E6FF", "#B8E0FF", "#A8FFE0", "#FFD6F0", "#FFF6D0"], "Iridescent pastel play-of-colour"),
    )
]


def _build_gradient_palette(stops: List[str], cyclic: bool = True) -> GradientPalette:
    """Construct an OKLCh-interpolated GradientPalette from a list of hex color stops."""
    n = len(stops)
    indexed_stops = []
    for i, h in enumerate(stops):
        pos = i / max(1, n - 1)
        rgb = hex_to_rgb255(h)
        indexed_stops.append((pos, rgb))
    return GradientPalette(indexed_stops, cyclic=cyclic)


class CinemaPalette:
    """Wrapper around a cinema-grade palette with OKLCh sampling and discrete role extraction."""

    def __init__(self, p_id: str, name: str, hex_stops: List[str], description: str = ""):
        self.id = p_id
        self.name = name
        self.hex_stops = hex_stops
        self.description = description
        self.gradient = _build_gradient_palette(hex_stops, cyclic=True)
        self.non_cyclic_gradient = _build_gradient_palette(hex_stops, cyclic=False)

        # Precompute standard role colors for legacy consumers
        # Sampling 5 discrete positions across the non-cyclic gradient:
        # 0.0 -> dark, 0.25 -> body, 0.5 -> beat, 0.75 -> peak, 1.0 -> drop
        roles_rgb = self.non_cyclic_gradient.sample(np.array([0.0, 0.25, 0.5, 0.75, 1.0])) * 255.0
        self.roles = {
            "dark": roles_rgb[0].astype(int).tolist(),
            "body": roles_rgb[1].astype(int).tolist(),
            "beat": roles_rgb[2].astype(int).tolist(),
            "peak": roles_rgb[3].astype(int).tolist(),
            "drop": roles_rgb[4].astype(int).tolist(),
            "zone2_beat": roles_rgb[3].astype(int).tolist(),
            "zone2_peak": roles_rgb[4].astype(int).tolist(),
        }

    def sample(self, t: np.ndarray | float, cyclic: bool = True) -> np.ndarray:
        """Sample float perceptual RGB in [0, 1] shape (N, 3)."""
        grad = self.gradient if cyclic else self.non_cyclic_gradient
        return grad.sample(t)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize for /api/palettes endpoint."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "hex_stops": self.hex_stops,
            "colors": self.roles,
        }


# Global registry of cinema palettes
CINEMA_PALETTES: Dict[str, CinemaPalette] = {}
for spec in PALETTE_SPECS:
    cp = CinemaPalette(spec["id"], spec["name"], spec["stops"], spec.get("description", ""))
    CINEMA_PALETTES[spec["id"]] = cp


def sample_palette(palette_id: str, positions: np.ndarray | float, gamma: bool = True) -> np.ndarray:
    """Interpolate across a palette and optionally apply hardware gamma.

    Args:
        palette_id: Key in CINEMA_PALETTES.
        positions: Array of positions in [0, 1].
        gamma: If True, apply GAMMA_24_LUT.

    Returns:
        (N, 3) uint8 array.
    """
    palette = get_cinema_palette(palette_id)
    # CinemaPalette.sample returns (N, 3) float32 in [0, 1]
    rgb_float = palette.sample(positions, cyclic=True)
    rgb_u8 = (rgb_float * 255.0).astype(np.uint8)

    if gamma:
        return GAMMA_24_LUT[rgb_u8]
    return rgb_u8

# Fallback default palette
DEFAULT_PALETTE_KEY = "tokyo_midnight"


def get_palette(key: str | None) -> GradientPalette:
    """Retrieve the OKLCh GradientPalette for a given palette key with graceful fallback."""
    if not key or key not in CINEMA_PALETTES:
        # Check alias / legacy
        clean = str(key).lower().replace(" ", "_").replace("&", "").replace("-", "_")
        for k in CINEMA_PALETTES:
            if k == clean or k.replace("_", "") == clean.replace("_", ""):
                return CINEMA_PALETTES[k].gradient
        return CINEMA_PALETTES[DEFAULT_PALETTE_KEY].gradient
    return CINEMA_PALETTES[key].gradient


def get_cinema_palette(key: str | None) -> CinemaPalette:
    """Retrieve the CinemaPalette object for a given key."""
    if not key or key not in CINEMA_PALETTES:
        clean = str(key).lower().replace(" ", "_").replace("&", "").replace("-", "_")
        for k in CINEMA_PALETTES:
            if k == clean or k.replace("_", "") == clean.replace("_", ""):
                return CINEMA_PALETTES[k]
        return CINEMA_PALETTES[DEFAULT_PALETTE_KEY]
    return CINEMA_PALETTES[key]


def get_palettes_api_dict() -> Dict[str, Any]:
    """Return dictionary of all 16 palettes formatted for /api/palettes web API."""
    out = {}
    for k, p in CINEMA_PALETTES.items():
        out[k] = p.to_dict()
    return out

