"""Helpers for parameter naming and physics guidance in prompts."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from ..config import FROZEN_PARAMETERS, PARAM_BOUNDS


PHYSICS_PARAMETER_GUIDE = (
    "EF5 Parameter Overview for Calibration\n"
    "WM controls the total soil water storage capacity; higher WM increases infiltration and reduces runoff. "
    "B defines the shape of the variable infiltration curve; larger B yields more surface runoff for a given soil moisture. "
    "IM is the impervious area fraction—higher values reduce infiltration and increase runoff. "
    "KE scales potential evapotranspiration (PET); larger KE increases evaporation and decreases runoff. "
    "FC is the saturated hydraulic conductivity; higher FC allows faster infiltration, reducing surface flow. "
    "IWU sets the initial soil moisture; too high a value can exaggerate early runoff. "
    "TH determines the drainage threshold for channel initiation; a larger TH produces fewer, coarser channels. "
    "UNDER controls interflow velocity—higher values accelerate subsurface flow. "
    "LEAKI defines the leakage rate from the interflow layer; higher LEAKI speeds lateral drainage. "
    "ISU is the initial interflow storage; nonzero values may create unrealistic early peaks. "
    "ALPHA and BETA are routing parameters in the discharge equation Q = αA^β; increasing either slows wave propagation and broadens flood peaks. "
    "ALPHA0 applies the same relationship for non-channel cells. "
    "\n"
    "Snow17 Parameters (when snow modeling is enabled):\n"
    "UADJ is Rain-on-Snow Wind Function:Melt enhancement factor during rain-on-snow events; increasing UADJ intensifies flood peaks during warm rainfall events, decreasing UADJ dampens ROS-driven flood risk. "
    "MBASE is Base Melt Temperature:Temperature above which melt begins; increasing MBASE delays melt onset and shifts hydrograph later, decreasing MBASE initiates earlier melt and smoother seasonal runoff transition. "
    "MFMAX is Maximum Melt Factor: Upper seasonal non-rain melt coefficient (mm °C⁻¹ 6 hr⁻¹); increasing FMAX accelerates melt, advances timing, and sharpens peak flow, while decreasing it delays and smooths the melt hydrograph. "
    "MFMIN is Minimum Melt Factor: Lower seasonal non-rain melt coefficient; increasing MFMIN enhances winter melt and reduces spring peak magnitude, while decreasing MFMIN promotes greater snow retention and larger spring runoff pulses."
    "TIPM is Antecedent Temperature Index Parameter: Controls temperature memory in melt computation; increasing TIPM produces faster melt response to temperature changes, decreasing TIPM smooths and dampens short-term variability."
    "NMF is Negative Melt Factor: Cold-content/refreezing factor; increasing NMF enhances refreezing and delays meltwater release, decreasing it allows earlier drainage and higher early-season runoff pulses."
    "PLWHC is Percent Liquid Water Holding Capacity: Fraction of ice mass that can retain liquid water; increasing PLWHC delays runoff and attenuates peak discharge, decreasing PLWHC produces faster drainage and sharper hydrographs."
    "SCF is Snow Correction Factor: Multiplier applied to snowfall precipitation; increasing SCF increases SWE accumulation and seasonal melt runoff volume, while decreasing SCF reduces snow storage and spring peak discharge. "
    "The snow17 parameters impacts to streamflow from high to low: SCF,MFMAX,UADJ,MFMIN,MBASE,PLWHC,NMF,TIPM."
    "\n"
    "Together, these parameters govern infiltration, storage, routing, and snow processes. During calibration, adjust WM, B, IM, and FC to shape runoff volume; "
    "tune KE for evapotranspiration balance; modify ALPHA, BETA, UNDER, and LEAKI to match hydrograph timing; "
    "and for snow-dominated regions, adjust snow17 parameters to capture snowmelt timing and magnitude."
    "When calibrating with snow17 module involved, calibrate snow17 parameters in the first 5 rounds, then calibrate CREST water balance parameters to get right streaflow volumn, then calibrate the KW routing parameters to get right streaflow timing."
)


def _parameter_aliases() -> Dict[str, str]:
    numbered = [f"x{idx + 1}" for idx, _ in enumerate(PARAM_BOUNDS)]
    return {name: alias for name, alias in zip(PARAM_BOUNDS.keys(), numbered)}


def build_display_name_map(use_physics_information: bool) -> Dict[str, str]:
    """Return mapping from real parameter names to prompt-facing labels."""

    aliases = _parameter_aliases()
    return {name: (name if use_physics_information else aliases[name]) for name in PARAM_BOUNDS}


def display_parameters(values: Dict[str, float], display_map: Dict[str, str]) -> Dict[str, float]:
    return {display_map[name]: val for name, val in values.items() if name in display_map}


def invert_display_map(display_map: Dict[str, str]) -> Dict[str, str]:
    return {shown: real for real, shown in display_map.items()}


def render_parameter_guide(use_physics_information: bool, display_map: Dict[str, str]) -> str:
    if use_physics_information:
        return PHYSICS_PARAMETER_GUIDE

    display_names = [display_map[name] for name in PARAM_BOUNDS if name in display_map]
    frozen = [display_map[name] for name in FROZEN_PARAMETERS if name in display_map]
    frozen_text = ", ".join(frozen) if frozen else "none"
    return (
        "Parameters are anonymized for ablation. Use neutral labels "
        f"{', '.join(display_names)} with no assumed physical meaning. "
        f"Treat {frozen_text} as fixed and leave them unchanged."
    )


def translate_updates(updates: Dict[str, Any], reverse_display_map: Dict[str, str]) -> Dict[str, Any]:
    """Map anonymized parameter names back to their real counterparts."""

    translated: Dict[str, Any] = {}
    for key, value in updates.items():
        real_name = reverse_display_map.get(key, key)
        translated[real_name] = value
    return translated


def frozen_display_names(display_map: Dict[str, str]) -> Tuple[str, ...]:
    return tuple(display_map[name] for name in FROZEN_PARAMETERS if name in display_map)


__all__ = [
    "PHYSICS_PARAMETER_GUIDE",
    "build_display_name_map",
    "display_parameters",
    "invert_display_map",
    "render_parameter_guide",
    "translate_updates",
    "frozen_display_names",
]
