
"""
PLIQ transient thrust-curve solver

Model intent:
- Keep Zach's steady-state SPI / HEM / Dyer injector model as the instantaneous flow solver.
- Hold chamber pressure fixed at 400 psia during the liquid-fed transient.
- After dryout or loss of 400 psia operation, switch to compressible tank/feed
  vapor flow and solve a self-consistent, falling chamber pressure.
- After combustible vapor flow ends, model chamber blowdown from the actual
  chamber volume and throat area instead of forcing thrust to zero instantly.
- Use the same injector Cd and CAD flow areas from Zach's code.
- Keep the oxidizer regen-jacket pressure loss K*mdot^2/rho.
- Size ONE separate N2O sharp-edge upstream orifice at t=0.
- Then freeze that physical orifice diameter for the whole transient.
- March tank mass and energy through compressed-liquid, saturated two-phase,
  and post-dryout vapor states.
- Dyer evolves the tanks while liquid is delivered; choked/unchoked gas flow
  evolves them after dip-tube dryout.
- SPI and HEM are also solved independently at the same tank states for comparison plots.
- Interpolate delivered Isp and c* from the supplied CEA table versus chamber
  pressure and O/F: liquid-liquid at 298.15 K before tail mode, gas-gas at
  298.15 K during the vapor tail.

The requested initial design targets are:
    O/F = 10.3
    total mdot = 1.97 kg/s
    Pc = 400 psia
which imply
    fuel mdot target = 1.97 / (1 + 10.3)
    ox mdot target   = 1.97 - fuel mdot target

Important: with only an oxidizer metering orifice, the oxidizer flow can be sized, but the
fuel flow is set by the fuel hardware/model. Therefore both O/F and total mdot can be met
exactly only if the fuel-side steady-state result already equals the implied fuel target.
The script checks and prints that consistency at startup instead of silently changing fuel hardware.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Dict, List, Tuple
from pathlib import Path
from bisect import bisect_right
import csv
import math

from CoolProp.CoolProp import PropsSI

try:
    import numpy as np
    from scipy.spatial import cKDTree
    from scipy.optimize import minimize_scalar
    from scipy.optimize import minimize_scalar, brentq
    SCIPY_AVAILABLE = True
except ImportError:
    np = None
    cKDTree = None
    minimize_scalar = None
    SCIPY_AVAILABLE = False


# GLOBAL VARIABLES, CONVERSION FACTORS
PSI_TO_PA = 6894.757293168
IN_TO_M = 0.0254
IN2_TO_M2 = IN_TO_M ** 2
IN3_TO_M3 = IN_TO_M ** 3
GPM_TO_M3S = 6.30901964e-5
G0 = 9.80665
R_UNIVERSAL = 8.31446261815324


def f_to_k(temp_f: float) -> float:
    return (temp_f - 32.0) * 5.0 / 9.0 + 273.15


def k_to_f(temp_k: float) -> float:
    return (temp_k - 273.15) * 9.0 / 5.0 + 32.0

# CLASS DEFINITIONS
@dataclass
class RestrictionConfig:
    cga_cv: Optional[float] = None
    orifice_diameter_in: Optional[float] = None
    orifice_cd: float = 0.62
    regen_k: float = 0.0
    feedlines: float = 0.0


@dataclass
class InjectorConfig:
    fluid: str
    cd: float
    area_m2: float


@dataclass
class TankConfig:
    name: str
    fluid: str
    tank_volume_m3: float
    initial_total_mass_kg: float
    initial_temp_f: float
    ua_w_per_k: float = 0.0
    ambient_temp_f: float = 70.0
    minimum_liquid_mass_kg: float = 1e-4
    downstream_vapor_volume_m3: float = 0.0


@dataclass
class PropellantSideConfig:
    tank: TankConfig
    injector: InjectorConfig
    restrictions: RestrictionConfig = field(default_factory=RestrictionConfig)


@dataclass
class SimulationConfig:
    dt_s: float = 0.01
    max_time_s: float = 20.0

    # Zach's steady-state chamber pressure is an imposed input. (not anymore)
    chamber_pressure_psia: float = 400.0


    # Requested initial design point.
    target_of: float = 5
    target_total_mdot_kg_s: float = 1.97

    # Separate oxidizer sharp-edge orifice sizing range.
    ox_orifice_min_in: float = 0.02
    ox_orifice_max_in: float = 1.00
    ox_orifice_tol_in: float = 1e-7
    ox_orifice_solve_max_iterations: int = 100

    # Self-consistent upstream-loss solve.
    feed_tol_kg_s: float = 1e-7
    feed_max_iterations: int = 100

    # Quasi-steady chamber-pressure solve used only after the liquid-fed system
    # can no longer sustain the imposed design chamber pressure.
    chamber_pressure_tol_pa: float = 50.0
    chamber_solve_max_iterations: int = 60

    # Two-phase tank equilibrium solve.
    tank_temp_tol_k: float = 1e-7
    tank_solve_max_iterations: int = 100

    # Fallbacks used only by the final chamber-only blowdown approximation.
    # Feed-combustion thrust and the vapor-tail chamber solve use the supplied
    # phase/O-F/Pc CEA lookup instead.
    effective_isp_s: float = 222.07

    # First-pass chamber blowdown model. c* and gamma are preliminary constants;
    # chamber/throat dimensions are current CAD values supplied by the team.
    cstar_m_s: float = 1500.0
    performance_lookup_filename: str = "n2o_c2h6_of_pc_lookup.csv"
    chamber_gamma: float = 1.20
    chamber_volume_in3: float = 67.347
    throat_area_in2: float = 1.496
    contraction_ratio: float = 6.4
    expansion_ratio: float = 4.79
    ambient_pressure_psia: float = 14.7
    tailoff_e_foldings: float = 8.0
    tailoff_points_per_tau: int = 10

    # Define the practical end of the initial steady-state region as the first
    # time Dyer thrust differs from its initial solved value by this fraction.
    # Startup is treated as instantaneous. Shutdown is not fabricated: the
    # transient ends when a physical feed cutoff is reached.
    steady_state_deviation_fraction: float = 0.05

    # HEM max search. Every HEM call still re-solves the current-state maximum.
    # KDTree only supplies a nearby critical-pressure-ratio seed so we can use a
    # narrow bounded search instead of a full pressure sweep on every call.
    hem_global_scan_points: int = 40
    hem_local_half_width_fraction: float = 0.10
    hem_global_rescan_interval: int = 30
    hem_validation_fraction: float = 0.005

    # Console progress cadence for long transients.
    progress_every_steps: int = 50



@dataclass
class TankState:
    time_s: float
    total_mass_kg: float
    total_internal_energy_j: float
    temp_k: float
    pressure_pa: float
    quality: float
    liquid_mass_kg: float
    vapor_mass_kg: float
    control_volume_m3: float = 0.0
    downstream_volume_active: bool = False


class ThermoError(RuntimeError):
    pass

#==========================================
# INPUTS

#Run index
r=6

#Original Y-1 Injector values: Cd = .545, area_m2 = 1.30164e-05
#Idealized Y-1 Injector values for 0 feed line losses: Cd = .62 area = 2.1e-5
FUEL_INJECTOR = InjectorConfig(
    fluid="Ethane",
    cd=0.62,
    area_m2=3.3e-05,
)

OX_INJECTOR = InjectorConfig(
    fluid="NitrousOxide",
    cd=0.663,
    area_m2=1.99712e-04,
)

#Feed line and regen jacket total volumes in m^3
#UPDATE WHEN FLUID PLUMBING IS FINALIZED
FUEL_LINE_VOLUME_M3 = (
    math.pi * (0.333 ** 2) / 4.0 * 25.0 * IN3_TO_M3
)
OX_LINE_VOLUME_M3 = (
    math.pi * (0.584 ** 2) / 4.0 * 40.0 * IN3_TO_M3
)
OX_REGEN_VOLUME_M3 = 3.86 * IN3_TO_M3

#Tank data: propellant type, available volume in m^3, initial propellant mass, tank tamperature, ambient temp, and feed line volume (defined above)
#Note: pox = .695, pf = .296
#Assumed 10% ullage (hence the 0.9 which appears)
FUEL_TANK = TankConfig(
    name="fuel",
    fluid="Ethane",
    tank_volume_m3=2.556e-3, #initial mass / (pf * 0.9)
    initial_total_mass_kg= 0.681, #8l * 0.9 / (5/ρox + 1/ρf)
    initial_temp_f=85.0,
    ua_w_per_k=0.0,
    ambient_temp_f=85.0,
    downstream_vapor_volume_m3=FUEL_LINE_VOLUME_M3,
)

OX_TANK = TankConfig(
    name="oxidizer",
    fluid="NitrousOxide",
    tank_volume_m3=5.444e-3, #initial mass / (pox * 0.9)
    initial_total_mass_kg= 3.405, # ρox * (8l * 0.9 - mf / ρf)
    initial_temp_f=85.0,
    ua_w_per_k=0.0,
    ambient_temp_f=85.0,
    downstream_vapor_volume_m3=OX_LINE_VOLUME_M3 + OX_REGEN_VOLUME_M3,
)


#Feed line restrictions.
#Fuel does not have artificial restrictions.  Oxidizer sharp-edge orifice is sized at the beginning of the run.
#Only necessary inputs are nitrous sharp-edge orifice Cd, regen jacket k-value, and feed line pressure drop in pascals
FUEL_RESTRICTIONS = RestrictionConfig(
    cga_cv=None,
    orifice_diameter_in=None,
    orifice_cd=0.62,
    regen_k=0.0,
    feedlines = 5 * 6894.76, #5 psia
)

OX_RESTRICTIONS = RestrictionConfig(
    cga_cv=None,
    orifice_diameter_in=None,  # sized ONCE at t=0, then frozen
    orifice_cd=0.62,
    regen_k=7.81e07,
    feedlines = 5 * 6894.76, #5 psia
)

#Propellant object instantiation
FUEL_SIDE = PropellantSideConfig(FUEL_TANK, FUEL_INJECTOR, FUEL_RESTRICTIONS)
OX_SIDE = PropellantSideConfig(OX_TANK, OX_INJECTOR, OX_RESTRICTIONS)

#Simulation config parameters:
#Note that max time is simply an upper limit on run time if the simulation does not reach the pressure cutoff in the fluid tanks
#Simulation timestep(s), maximum run time, initial chamber pressure Pc (psia), target O/F ratio, performance values csv, chamber specific heat, chamber volume, and throat area
#Note that effective isp and c* are calculated live under the current regime of the solver at each timestep.  The values here are meaningless initialization values.
SIM = SimulationConfig(
    dt_s=0.01,
    max_time_s=20.0,
    chamber_pressure_psia=400.0,
    target_of=5,
    target_total_mdot_kg_s=1.97,
    effective_isp_s=222.07,
    cstar_m_s=1500,
    performance_lookup_filename="n2o_c2h6_of_pc_lookup.csv",
    chamber_gamma=1.20,
    chamber_volume_in3=67.347,
    throat_area_in2=1.496,
)
SIM.chamber_gamma

# -----------------------------------------------------------------------------
# Delivered CEA performance lookup: phase case x chamber pressure x O/F
# -----------------------------------------------------------------------------

_PERFORMANCE_LOOKUP_CACHE = {}


def _load_performance_lookup(sim):
    path = Path(__file__).resolve().with_name(sim.performance_lookup_filename)
    cache_key = str(path)
    if cache_key in _PERFORMANCE_LOOKUP_CACHE:
        return _PERFORMANCE_LOOKUP_CACHE[cache_key]

    if not path.exists():
        raise FileNotFoundError(
            f"Missing CEA performance lookup: {path}. Keep "
            f"{sim.performance_lookup_filename} beside this solver."
        )

    lookup = {}
    with path.open("r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            phase_case = row["phase_case"].strip()
            pc_psia = float(row["pc_psia"])
            of_ratio = float(row["of_ratio"])
            point = (
                float(row["estimated_isp_s"]),
                float(row["estimated_cstar_m_s"]),
            )
            lookup.setdefault(phase_case, {}).setdefault(pc_psia, {})[of_ratio] = point

    required_cases = {"gas-gas_298K", "liquid-liquid_298K"}
    missing_cases = required_cases.difference(lookup)
    if missing_cases:
        raise ValueError(f"CEA lookup is missing phase cases: {sorted(missing_cases)}")

    _PERFORMANCE_LOOKUP_CACHE[cache_key] = lookup
    return lookup


def _linear_interpolate(x, x0, x1, y0, y1):
    if abs(x1 - x0) <= 1e-15:
        return y0
    fraction = (x - x0) / (x1 - x0)
    return y0 + fraction * (y1 - y0)


def _bracket_clamped(values, target):
    """Return bounding values; clamp instead of extrapolating outside the table."""
    if target <= values[0]:
        return values[0], values[0]
    if target >= values[-1]:
        return values[-1], values[-1]
    upper_index = bisect_right(values, target)
    return values[upper_index - 1], values[upper_index]


def lookup_delivered_performance(sim, phase_case, pc_psia, of_ratio):
    """Bilinearly interpolate delivered ambient Isp and delivered c*."""
    lookup = _load_performance_lookup(sim)
    if phase_case not in lookup:
        raise ValueError(f"Unknown CEA phase case: {phase_case}")
    if not math.isfinite(of_ratio) or of_ratio <= 0.0:
        raise ValueError(f"Invalid O/F ratio for CEA lookup: {of_ratio}")

    phase_data = lookup[phase_case]
    pressure_values = sorted(phase_data)
    pc0, pc1 = _bracket_clamped(pressure_values, pc_psia)

    def interpolate_at_pressure(pc_key):
        of_data = phase_data[pc_key]
        of_values = sorted(of_data)
        of0, of1 = _bracket_clamped(of_values, of_ratio)
        isp0, cstar0 = of_data[of0]
        isp1, cstar1 = of_data[of1]
        return (
            _linear_interpolate(of_ratio, of0, of1, isp0, isp1),
            _linear_interpolate(of_ratio, of0, of1, cstar0, cstar1),
        )

    isp0, cstar0 = interpolate_at_pressure(pc0)
    isp1, cstar1 = interpolate_at_pressure(pc1)
    return {
        "estimated_isp_s": _linear_interpolate(pc_psia, pc0, pc1, isp0, isp1),
        "estimated_cstar_m_s": _linear_interpolate(
            pc_psia, pc0, pc1, cstar0, cstar1
        ),
        "phase_case": phase_case,
    }


# -----------------------------------------------------------------------------
# Saturated tank thermodynamics
# -----------------------------------------------------------------------------

def sat_props(fluid: str, temp_k: float) -> Dict[str, float]:
    return {
        "p": PropsSI("P", "T", temp_k, "Q", 0, fluid),
        "rho_l": PropsSI("D", "T", temp_k, "Q", 0, fluid),
        "rho_v": PropsSI("D", "T", temp_k, "Q", 1, fluid),
        "u_l": PropsSI("U", "T", temp_k, "Q", 0, fluid),
        "u_v": PropsSI("U", "T", temp_k, "Q", 1, fluid),
        "h_l": PropsSI("H", "T", temp_k, "Q", 0, fluid),
        "h_v": PropsSI("H", "T", temp_k, "Q", 1, fluid),
        "s_l": PropsSI("S", "T", temp_k, "Q", 0, fluid),
        "s_v": PropsSI("S", "T", temp_k, "Q", 1, fluid),
    }


def saturation_quality_from_specific_volume(volume_m3, mass_kg, rho_l, rho_v):
    v = volume_m3 / mass_kg
    v_l = 1.0 / rho_l
    v_v = 1.0 / rho_v
    return (v - v_l) / (v_v - v_l)


def mixture_internal_energy(quality, u_l, u_v):
    return (1.0 - quality) * u_l + quality * u_v


def tank_specific_u_from_T_rho(fluid: str, temp_k: float, rho: float) -> float:
    """Specific internal energy at fixed T and bulk density, including compressed liquid."""
    t_crit = PropsSI("Tcrit", fluid)

    if temp_k < t_crit:
        sp = sat_props(fluid, temp_k)
        # Inside the saturation dome, build the equilibrium mixture explicitly.
        if sp["rho_v"] <= rho <= sp["rho_l"]:
            v = 1.0 / rho
            v_l = 1.0 / sp["rho_l"]
            v_v = 1.0 / sp["rho_v"]
            x = (v - v_l) / (v_v - v_l)
            return mixture_internal_energy(x, sp["u_l"], sp["u_v"])

    # Compressed liquid, superheated vapor, or supercritical single phase.
    return PropsSI("U", "T", temp_k, "D", rho, fluid)


def equilibrium_state_from_T_m_V(fluid, temp_k, mass_kg, volume_m3, time_s=0.0):
    """
    Build a rigid-tank equilibrium state from T, m, and V.

    quality meanings used here:
      -1.0 : single-phase compressed liquid / dense fluid
       0..1 : saturated two-phase mixture
       1.0  : vapor-only state
    """
    if mass_kg <= 0.0 or volume_m3 <= 0.0:
        raise ThermoError("Tank mass and volume must be positive.")

    rho = mass_kg / volume_m3
    t_crit = PropsSI("Tcrit", fluid)

    if temp_k < t_crit:
        sp = sat_props(fluid, temp_k)

        if rho > sp["rho_l"] * (1.0 + 1e-10):
            # Compressed/subcooled liquid.  Use the real T-rho EOS state rather than
            # forcing saturation.  There is no vapor mass yet.
            pressure_pa = PropsSI("P", "T", temp_k, "D", rho, fluid)
            u = PropsSI("U", "T", temp_k, "D", rho, fluid)
            return TankState(
                time_s=time_s,
                total_mass_kg=mass_kg,
                total_internal_energy_j=mass_kg * u,
                temp_k=temp_k,
                pressure_pa=pressure_pa,
                quality=-1.0,
                liquid_mass_kg=mass_kg,
                vapor_mass_kg=0.0,
                control_volume_m3=volume_m3,
            )

        if rho >= sp["rho_v"] * (1.0 - 1e-10):
            x = saturation_quality_from_specific_volume(
                volume_m3, mass_kg, sp["rho_l"], sp["rho_v"]
            )
            x = min(max(x, 0.0), 1.0)
            u_mix = mixture_internal_energy(x, sp["u_l"], sp["u_v"])
            vapor_mass = x * mass_kg
            return TankState(
                time_s=time_s,
                total_mass_kg=mass_kg,
                total_internal_energy_j=mass_kg * u_mix,
                temp_k=temp_k,
                pressure_pa=sp["p"],
                quality=x,
                liquid_mass_kg=mass_kg - vapor_mass,
                vapor_mass_kg=vapor_mass,
                control_volume_m3=volume_m3,
            )

    # Vapor-only or supercritical state.  We retain it so the normal liquid cutoff
    # can stop the burn cleanly rather than throwing a phase-model error.
    pressure_pa = PropsSI("P", "T", temp_k, "D", rho, fluid)
    u = PropsSI("U", "T", temp_k, "D", rho, fluid)
    return TankState(
        time_s=time_s,
        total_mass_kg=mass_kg,
        total_internal_energy_j=mass_kg * u,
        temp_k=temp_k,
        pressure_pa=pressure_pa,
        quality=1.0,
        liquid_mass_kg=0.0,
        vapor_mass_kg=mass_kg,
        control_volume_m3=volume_m3,
    )


# -----------------------------------------------------------------------------
# Zach's SPI / HEM / Dyer model
# -----------------------------------------------------------------------------

def calculate_spi(cd, area_m2, rho, p_in, p_out):
    dp = max(p_in - p_out, 0.0)
    return cd * area_m2 * math.sqrt(2.0 * rho * dp)


class HEMCriticalPressureFinder:
    """
    KDTree-assisted HEM critical-pressure search.

    The tree never reuses an old HEM maximum as the answer. It only returns the
    critical-pressure ratio from the nearest previously solved inlet state as a
    starting guess. The mass-flux maximum is then solved again using the current
    h_in and s_in.
    """

    def __init__(self):
        self._features: List[List[float]] = []
        self._pressure_ratios: List[float] = []
        self._tree = None
        self._dirty = False
        self.calls = 0
        self.local_seed_calls = 0
        self.global_scans = 0

    @staticmethod
    def _feature(p_in: float, h_in: float, s_in: float) -> List[float]:
        return [math.log(max(p_in, 1.0)), h_in / 1e5, s_in / 1e3]

    def nearest_ratio(self, p_in: float, h_in: float, s_in: float) -> Optional[float]:
        if not SCIPY_AVAILABLE or not self._features:
            return None
        if self._tree is None or self._dirty:
            self._tree = cKDTree(np.asarray(self._features, dtype=float))
            self._dirty = False
        _, idx = self._tree.query(
            np.asarray(self._feature(p_in, h_in, s_in), dtype=float), k=1
        )
        return self._pressure_ratios[int(idx)]

    def add(self, p_in: float, h_in: float, s_in: float, p_crit: float):
        if p_in <= 0.0:
            return
        self._features.append(self._feature(p_in, h_in, s_in))
        self._pressure_ratios.append(p_crit / p_in)
        self._dirty = True


HEM_FINDERS: Dict[str, HEMCriticalPressureFinder] = {}


def _hem_mass_flux(fluid: str, pressure_pa: float, enthalpy_in: float, entropy_in: float) -> float:
    try:
        rho = PropsSI("D", "P", pressure_pa, "S", entropy_in, fluid)
        h = PropsSI("H", "P", pressure_pa, "S", entropy_in, fluid)
    except Exception:
        return float("nan")

    dh = enthalpy_in - h
    if dh <= 0.0 or rho <= 0.0 or not math.isfinite(rho):
        return 0.0
    return rho * math.sqrt(2.0 * dh)


def _hem_global_scan(fluid, enthalpy_in, entropy_in, low, high, sim):
    candidates: List[Tuple[float, float]] = []
    n = max(sim.hem_global_scan_points, 8)
    for i in range(n + 1):
        p = low + (high - low) * i / n
        g = _hem_mass_flux(fluid, p, enthalpy_in, entropy_in)
        if math.isfinite(g):
            candidates.append((g, p))
    if not candidates:
        return 0.0, high
    return max(candidates, key=lambda item: item[0])


def find_hem_maximum(fluid, enthalpy_in, entropy_in, p_in, sim: SimulationConfig):
    """Re-solve the HEM maximum for the current thermodynamic state.

    First/new states and periodic guard calls use a global pressure scan. Most
    later calls use the nearest KDTree critical-pressure ratio to define a narrow
    current-state search window, then scipy's bounded optimizer evaluates the new
    mass-flux curve in that window. Three cheap current-state validation probes
    guard against the true maximum moving outside the local window; if they beat
    the local result by the configured margin, a global scan is triggered.
    """
    finder = HEM_FINDERS.setdefault(fluid, HEMCriticalPressureFinder())
    finder.calls += 1

    low = p_in * 0.2
    high = p_in * 0.9995
    if high <= low:
        return 0.0, p_in

    ratio_guess = finder.nearest_ratio(p_in, enthalpy_in, entropy_in)
    force_global = (
        ratio_guess is None
        or not SCIPY_AVAILABLE
        or finder.calls % max(sim.hem_global_rescan_interval, 1) == 0
    )

    if force_global:
        finder.global_scans += 1
        g_seed, p_seed = _hem_global_scan(
            fluid, enthalpy_in, entropy_in, low, high, sim
        )
    else:
        finder.local_seed_calls += 1
        p_seed = min(max(ratio_guess * p_in, low), high)
        g_seed = _hem_mass_flux(fluid, p_seed, enthalpy_in, entropy_in)
        if not math.isfinite(g_seed):
            finder.global_scans += 1
            g_seed, p_seed = _hem_global_scan(
                fluid, enthalpy_in, entropy_in, low, high, sim
            )

    width = sim.hem_local_half_width_fraction * (high - low)
    local_lo = max(low, p_seed - width)
    local_hi = min(high, p_seed + width)

    g_max = max(g_seed, 0.0)
    p_crit = p_seed

    if SCIPY_AVAILABLE and local_hi > local_lo:
        result = minimize_scalar(
            lambda p: -_hem_mass_flux(fluid, p, enthalpy_in, entropy_in),
            bounds=(local_lo, local_hi),
            method="bounded",
            options={"xatol": max(1.0, 1e-8 * p_in)},
        )
        if result.success and math.isfinite(result.fun):
            p_crit = float(result.x)
            g_max = max(0.0, -float(result.fun))

    # Cheap current-state guard probes. If the local KDTree-seeded solve appears
    # to have missed a better region, fall back to a full current-state scan and
    # locally refine that result too.
    if not force_global:
        guard_pressures = (
            low + 0.20 * (high - low),
            low + 0.50 * (high - low),
            low + 0.80 * (high - low),
        )
        guard_best = (g_max, p_crit)
        for p_guard in guard_pressures:
            g_guard = _hem_mass_flux(fluid, p_guard, enthalpy_in, entropy_in)
            if math.isfinite(g_guard) and g_guard > guard_best[0]:
                guard_best = (g_guard, p_guard)

        if guard_best[0] > g_max * (1.0 + sim.hem_validation_fraction):
            finder.global_scans += 1
            g_seed, p_seed = _hem_global_scan(
                fluid, enthalpy_in, entropy_in, low, high, sim
            )
            local_lo = max(low, p_seed - width)
            local_hi = min(high, p_seed + width)
            g_max, p_crit = g_seed, p_seed
            if SCIPY_AVAILABLE and local_hi > local_lo:
                result = minimize_scalar(
                    lambda p: -_hem_mass_flux(fluid, p, enthalpy_in, entropy_in),
                    bounds=(local_lo, local_hi),
                    method="bounded",
                    options={"xatol": max(1.0, 1e-8 * p_in)},
                )
                if result.success and math.isfinite(result.fun):
                    p_crit = float(result.x)
                    g_max = max(0.0, -float(result.fun))

    finder.add(p_in, enthalpy_in, entropy_in, p_crit)
    return g_max, p_crit


def calculate_hem(fluid, cd, area_m2, enthalpy_in, entropy_in, p_in, p_out, sim):
    if p_out >= p_in:
        return 0.0, p_in, False

    biggest_flux, p_crit = find_hem_maximum(
        fluid, enthalpy_in, entropy_in, p_in, sim
    )

    is_choked = p_out < p_crit
    if is_choked:
        solved_flux = biggest_flux
    else:
        solved_flux = _hem_mass_flux(fluid, p_out, enthalpy_in, entropy_in)
        if not math.isfinite(solved_flux):
            solved_flux = 0.0

    return solved_flux * cd * area_m2, p_crit, is_choked


def calculate_kappa(p_in, p_out, vapor_pressure):
    numerator = max(p_in - p_out, 0.0)
    denominator = max(vapor_pressure - p_out, 1.0)
    return math.sqrt(numerator / denominator)


def injector_model_flows(
    injector: InjectorConfig,
    tank_temp_k: float,
    tank_pressure_pa: float,
    injector_inlet_pressure_pa: float,
    chamber_pressure_pa: float,
    sim: SimulationConfig,
) -> Dict[str, float]:
    if injector_inlet_pressure_pa <= chamber_pressure_pa:
        return {
            "spi": 0.0,
            "hem": 0.0,
            "dyer": 0.0,
            "kappa": 0.0,
            "quality_in": float("nan"),
            "rho_in": float("nan"),
            "hem_choked": 0.0,
            "hem_choke_pressure_pa": float("nan"),
        }

    fluid = injector.fluid
    p_sat = PropsSI("P", "T", tank_temp_k, "Q", 0, fluid)
    h_sat_liq = PropsSI("H", "T", tank_temp_k, "Q", 0, fluid)

    # If the rigid tank is compressed liquid, use its actual tank enthalpy as the
    # source state.  Otherwise the dip tube withdraws saturated liquid.
    if tank_pressure_pa > p_sat * (1.0 + 1e-7):
        h_source = PropsSI("H", "T", tank_temp_k, "P", tank_pressure_pa, fluid)
    else:
        h_source = h_sat_liq

    # Upstream restrictions are modeled as an isenthalpic pressure drop.  This
    # naturally handles compressed liquid staying liquid or flashing before the injector.
    try:
        if (
            abs(injector_inlet_pressure_pa - p_sat) / p_sat < 1e-7
            and abs(h_source - h_sat_liq) / max(abs(h_sat_liq), 1.0) < 1e-7
        ):
            rho_in = PropsSI("D", "T", tank_temp_k, "Q", 0, fluid)
            h_in = h_sat_liq
            s_in = PropsSI("S", "T", tank_temp_k, "Q", 0, fluid)
            q_in = 0.0
        else:
            h_in = h_source
            rho_in = PropsSI("D", "P", injector_inlet_pressure_pa, "H", h_in, fluid)
            s_in = PropsSI("S", "P", injector_inlet_pressure_pa, "H", h_in, fluid)
            q_in = PropsSI("Q", "P", injector_inlet_pressure_pa, "H", h_in, fluid)
    except Exception:
        return {
            "spi": 0.0, "hem": 0.0, "dyer": 0.0, "kappa": 0.0,
            "quality_in": float("nan"), "rho_in": float("nan"),
            "hem_choked": 0.0, "hem_choke_pressure_pa": float("nan"),
        }

    # Dyer uses the saturation/vapor pressure associated with the current temperature,
    # not the elevated compressed-liquid tank pressure.
    vapor_p = p_sat

    spi = calculate_spi(
        injector.cd, injector.area_m2, rho_in,
        injector_inlet_pressure_pa, chamber_pressure_pa
    )
    hem, p_crit, is_choked = calculate_hem(
        fluid, injector.cd, injector.area_m2,
        h_in, s_in, injector_inlet_pressure_pa, chamber_pressure_pa, sim
    )

    kappa = calculate_kappa(injector_inlet_pressure_pa, chamber_pressure_pa, vapor_p)
    w_spi = kappa / (1.0 + kappa)
    w_hem = 1.0 / (1.0 + kappa)
    dyer = w_spi * spi + w_hem * hem

    return {
        "spi": spi,
        "hem": hem,
        "dyer": dyer,
        "kappa": kappa,
        "quality_in": q_in,
        "rho_in": rho_in,
        "hem_choked": 1.0 if is_choked else 0.0,
        "hem_choke_pressure_pa": p_crit,
    }


# -----------------------------------------------------------------------------
# Upstream losses
# -----------------------------------------------------------------------------

def cga_pressure_drop_pa(mdot, rho, cga_cv):
    if cga_cv is None or cga_cv <= 0.0 or mdot <= 0.0:
        return 0.0
    q_m3_s = mdot / rho
    q_gpm = q_m3_s / GPM_TO_M3S
    sg = rho / 999.016
    dp_psi = sg * (q_gpm / cga_cv) ** 2
    return dp_psi * PSI_TO_PA


def sharp_orifice_pressure_drop_pa(mdot, rho, diameter_in, cd):
    if diameter_in is None or diameter_in <= 0.0 or mdot <= 0.0:
        return 0.0
    d = diameter_in * IN_TO_M
    area = math.pi * d * d / 4.0
    return (mdot / (cd * area)) ** 2 / (2.0 * rho)


def regen_pressure_drop_pa(mdot, rho, regen_k):
    if regen_k <= 0.0 or mdot <= 0.0:
        return 0.0
    return regen_k * mdot * mdot / rho

# UNDER DEVELOPMENT, update as needed
def feed_line_drop_pa(mdot, rho, feedlines):
    return feedlines

def total_upstream_drop_pa(mdot, rho_liq, restrictions):
    dp_cga = cga_pressure_drop_pa(mdot, rho_liq, restrictions.cga_cv)
    dp_orifice = sharp_orifice_pressure_drop_pa(
        mdot, rho_liq, restrictions.orifice_diameter_in, restrictions.orifice_cd
    )
    dp_regen = regen_pressure_drop_pa(mdot, rho_liq, restrictions.regen_k)
    feed_line_drop = feed_line_drop_pa(mdot, rho_liq, restrictions.feedlines)
    return {
        "cga": dp_cga,
        "orifice": dp_orifice,
        "regen": dp_regen,
        "feed lines": feed_line_drop,
        "total": dp_cga + dp_orifice + dp_regen + feed_line_drop,
    }


def effective_vapor_cda_m2(side):
    """
    Approximate restrictions in series as one effective gas-flow Cd*A.

    The injector, sized sharp-edge orifice, and regen K are combined through
    their quadratic-flow resistances. The regen conversion follows directly
    from dp = K*mdot^2/rho = mdot^2/(2*rho*(CdA)^2). This is a first-pass
    extension of the liquid CFD loss coefficient into vapor service.
    """
    cda_values = [side.injector.cd * side.injector.area_m2]
    restrictions = side.restrictions

    if restrictions.orifice_diameter_in is not None and restrictions.orifice_diameter_in > 0.0:
        diameter_m = restrictions.orifice_diameter_in * IN_TO_M
        area_m2 = math.pi * diameter_m * diameter_m / 4.0
        cda_values.append(restrictions.orifice_cd * area_m2)

    if restrictions.regen_k > 0.0:
        cda_values.append(1.0 / math.sqrt(2.0 * restrictions.regen_k))

    inverse_square_sum = sum(1.0 / (cda * cda) for cda in cda_values if cda > 0.0)
    if inverse_square_sum <= 0.0:
        return 0.0
    return 1.0 / math.sqrt(inverse_square_sum)


def compressible_vapor_mdot(cda_m2, p_up_pa, temp_k, p_down_pa, gamma, gas_constant):
    """Ideal-gas choked/unchoked mass flow through an effective restriction."""
    if (
        cda_m2 <= 0.0
        or p_up_pa <= p_down_pa
        or temp_k <= 0.0
        or gamma <= 1.0
        or gas_constant <= 0.0
    ):
        return 0.0, False

    pressure_ratio = max(min(p_down_pa / p_up_pa, 1.0), 0.0)
    critical_ratio = (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))

    if pressure_ratio <= critical_ratio:
        factor = math.sqrt(gamma / (gas_constant * temp_k))
        factor *= (2.0 / (gamma + 1.0)) ** (
            (gamma + 1.0) / (2.0 * (gamma - 1.0))
        )
        return cda_m2 * p_up_pa * factor, True

    bracket = (
        pressure_ratio ** (2.0 / gamma)
        - pressure_ratio ** ((gamma + 1.0) / gamma)
    )
    if bracket <= 0.0:
        return 0.0, False
    factor = math.sqrt(
        (2.0 * gamma / (gas_constant * temp_k * (gamma - 1.0))) * bracket
    )
    return cda_m2 * p_up_pa * factor, False


def solve_vapor_side_flow(side, tank_state, chamber_pressure_pa):
    """Solve post-dryout vapor discharge through the lumped feed restrictions."""
    if tank_state.pressure_pa <= chamber_pressure_pa or tank_state.total_mass_kg <= 1e-9:
        return _zero_flow_result(tank_state.pressure_pa)

    volume_m3 = max(tank_state.control_volume_m3, side.tank.tank_volume_m3)
    rho = tank_state.total_mass_kg / volume_m3
    try:
        t_crit = PropsSI("Tcrit", side.tank.fluid)
        if tank_state.temp_k < t_crit:
            # The dip tube remains in vapor-delivery mode after dryout even if
            # adiabatic cooling creates an equilibrium liquid fraction.
            cp = PropsSI("Cpmass", "T", tank_state.temp_k, "Q", 1, side.tank.fluid)
            cv = PropsSI("Cvmass", "T", tank_state.temp_k, "Q", 1, side.tank.fluid)
        else:
            cp = PropsSI("Cpmass", "T", tank_state.temp_k, "D", rho, side.tank.fluid)
            cv = PropsSI("Cvmass", "T", tank_state.temp_k, "D", rho, side.tank.fluid)
        molar_mass = PropsSI("M", side.tank.fluid)
        gamma = cp / cv
        gas_constant = R_UNIVERSAL / molar_mass
    except Exception as exc:
        raise ThermoError(f"{side.tank.name}: could not evaluate vapor properties: {exc}")

    # Keep the ideal-gas approximation in a physically reasonable range near
    # saturation/critical conditions where Cp/Cv can become numerically large.
    gamma = min(max(gamma, 1.01), 2.0)
    cda_m2 = effective_vapor_cda_m2(side)
    mdot, choked = compressible_vapor_mdot(
        cda_m2,
        tank_state.pressure_pa,
        tank_state.temp_k,
        chamber_pressure_pa,
        gamma,
        gas_constant,
    )

    return {
        "mdot": mdot,
        "injector_inlet_pressure_pa": tank_state.pressure_pa,
        "dp_cga_pa": 0.0,
        "dp_orifice_pa": 0.0,
        "dp_regen_pa": 0.0,
        "dp_total_upstream_pa": max(tank_state.pressure_pa - chamber_pressure_pa, 0.0),
        "spi": mdot,
        "hem": mdot,
        "dyer": mdot,
        "kappa": float("nan"),
        "hem_choked": float(choked),
        "hem_choke_pressure_pa": float("nan"),
        "flow_regime": "vapor",
        "vapor_gamma": gamma,
        "vapor_cda_m2": cda_m2,
    }


def _zero_flow_result(tank_pressure_pa):
    return {
        "mdot": 0.0,
        "injector_inlet_pressure_pa": tank_pressure_pa,
        "dp_cga_pa": 0.0,
        "dp_orifice_pa": 0.0,
        "dp_regen_pa": 0.0,
        "dp_total_upstream_pa": 0.0,
        "spi": 0.0,
        "hem": 0.0,
        "dyer": 0.0,
        "kappa": 0.0,
        "hem_choked": 0.0,
        "hem_choke_pressure_pa": float("nan"),
        "flow_regime": "none",
        "vapor_gamma": float("nan"),
        "vapor_cda_m2": float("nan"),
    }


def solve_side_flow(
    side: PropellantSideConfig,
    tank_state: TankState,
    chamber_pressure_pa: float,
    sim: SimulationConfig,
    model: str = "dyer",
) -> Dict[str, float]:
    """
    Solve one side self-consistently for the selected instantaneous model.

    model = 'dyer' is the physical transient model used to deplete the tanks.
    model = 'spi' and 'hem' are independently solved comparison cases for plotting.
    """
    model = model.lower()
    if model not in ("dyer", "spi", "hem"):
        raise ValueError("model must be 'dyer', 'spi', or 'hem'")

    if tank_state.pressure_pa <= chamber_pressure_pa:
        return _zero_flow_result(tank_state.pressure_pa)
    if (
        tank_state.downstream_volume_active
        or tank_state.liquid_mass_kg <= side.tank.minimum_liquid_mass_kg
    ):
        return solve_vapor_side_flow(side, tank_state, chamber_pressure_pa)

    if tank_state.quality < 0.0:
        # Entire tank contents are compressed liquid, so use the actual bulk density.
        rho_liq = tank_state.total_mass_kg / side.tank.tank_volume_m3
    else:
        rho_liq = PropsSI("D", "T", tank_state.temp_k, "Q", 0, side.tank.fluid)

    no_loss_models = injector_model_flows(
        side.injector, tank_state.temp_k, tank_state.pressure_pa,
        tank_state.pressure_pa, chamber_pressure_pa, sim
    )
    mdot_hi = max(no_loss_models[model], 0.0)
    if mdot_hi <= sim.feed_tol_kg_s:
        return _zero_flow_result(tank_state.pressure_pa)

    def evaluate(mdot_trial):
        drops = total_upstream_drop_pa(mdot_trial, rho_liq, side.restrictions)
        p_inj = max(tank_state.pressure_pa - drops["total"], chamber_pressure_pa)
        flows = injector_model_flows(
            side.injector, tank_state.temp_k, tank_state.pressure_pa,
            p_inj, chamber_pressure_pa, sim
        )
        return flows[model] - mdot_trial, drops, p_inj, flows

    lo = 0.0
    hi = mdot_hi
    f_lo, _, _, _ = evaluate(lo)
    f_hi, drops_hi, p_hi, flows_hi = evaluate(hi)

    if abs(f_hi) <= sim.feed_tol_kg_s:
        mdot = hi
        drops = drops_hi
        p_inj = p_hi
        flows = flows_hi
    else:
        if f_hi > 0.0:
            trial_hi = hi
            bracketed = False
            for _ in range(25):
                trial_hi *= 1.5
                f_trial, _, _, _ = evaluate(trial_hi)
                if f_trial <= 0.0:
                    hi = trial_hi
                    f_hi = f_trial
                    bracketed = True
                    break
            if not bracketed:
                raise RuntimeError(f"{side.tank.name}: could not bracket {model} feed-flow root")

        drops = None
        p_inj = tank_state.pressure_pa
        flows = no_loss_models
        for _ in range(sim.feed_max_iterations):
            mid = 0.5 * (lo + hi)
            f_mid, drops_mid, p_mid, flows_mid = evaluate(mid)
            drops, p_inj, flows = drops_mid, p_mid, flows_mid
            if abs(f_mid) <= sim.feed_tol_kg_s or (hi - lo) <= sim.feed_tol_kg_s:
                lo = hi = mid
                break
            if f_mid > 0.0:
                lo = mid
                f_lo = f_mid
            else:
                hi = mid
                f_hi = f_mid

        mdot = 0.5 * (lo + hi)
        _, drops, p_inj, flows = evaluate(mdot)

    return {
        "mdot": mdot,
        "injector_inlet_pressure_pa": p_inj,
        "dp_cga_pa": drops["cga"],
        "dp_orifice_pa": drops["orifice"],
        "dp_regen_pa": drops["regen"],
        "dp_total_upstream_pa": drops["total"],
        "spi": flows["spi"],
        "hem": flows["hem"],
        "dyer": flows["dyer"],
        "kappa": flows["kappa"],
        "hem_choked": flows["hem_choked"],
        "hem_choke_pressure_pa": flows["hem_choke_pressure_pa"],
        "flow_regime": "liquid",
        "vapor_gamma": float("nan"),
        "vapor_cda_m2": float("nan"),
    }


# -----------------------------------------------------------------------------
# Size the separate oxidizer sharp-edge orifice ONCE at t=0
# -----------------------------------------------------------------------------

def size_initial_oxidizer_orifice(
    ox: PropellantSideConfig,
    ox_state: TankState,
    chamber_pressure_pa: float,
    target_ox_mdot: float,
    sim: SimulationConfig,
) -> Tuple[float, Dict[str, float]]:

    def flow_at_diameter(diameter_in):
        ox.restrictions.orifice_diameter_in = diameter_in
        return solve_side_flow(ox, ox_state, chamber_pressure_pa, sim, model="dyer")

    lo = sim.ox_orifice_min_in
    hi = sim.ox_orifice_max_in
    flow_lo = flow_at_diameter(lo)
    flow_hi = flow_at_diameter(hi)

    f_lo = flow_lo["mdot"] - target_ox_mdot
    f_hi = flow_hi["mdot"] - target_ox_mdot

    if f_lo > 0.0:
        raise RuntimeError(
            f"Even the minimum oxidizer orifice ({lo:.4f} in) flows "
            f"{flow_lo['mdot']:.6f} kg/s, above target {target_ox_mdot:.6f} kg/s."
        )
    if f_hi < 0.0:
        raise RuntimeError(
            f"Even the maximum oxidizer orifice ({hi:.4f} in) only flows "
            f"{flow_hi['mdot']:.6f} kg/s, below target {target_ox_mdot:.6f} kg/s."
        )

    best_flow = flow_hi
    for _ in range(sim.ox_orifice_solve_max_iterations):
        mid = 0.5 * (lo + hi)
        mid_flow = flow_at_diameter(mid)
        residual = mid_flow["mdot"] - target_ox_mdot
        best_flow = mid_flow

        if abs(residual) <= sim.feed_tol_kg_s or (hi - lo) <= sim.ox_orifice_tol_in:
            lo = hi = mid
            break

        if residual < 0.0:
            lo = mid
        else:
            hi = mid

    diameter = 0.5 * (lo + hi)
    ox.restrictions.orifice_diameter_in = diameter
    best_flow = solve_side_flow(ox, ox_state, chamber_pressure_pa, sim, model="dyer")
    return diameter, best_flow


# -----------------------------------------------------------------------------
# Tank transient update
# -----------------------------------------------------------------------------

def tank_energy_residual_general(fluid, temp_k, mass_kg, volume_m3, target_total_u_j):
    rho = mass_kg / volume_m3
    try:
        u = tank_specific_u_from_T_rho(fluid, temp_k, rho)
    except Exception:
        return float("nan")
    return mass_kg * u - target_total_u_j


def solve_tank_temperature_general(fluid, mass_kg, volume_m3, target_total_u_j, previous_temp_k, sim):
    """Solve rigid-tank T from m, V, U across compressed-liquid and two-phase states."""
    t_min = PropsSI("Ttriple", fluid) + 0.5
    t_crit = PropsSI("Tcrit", fluid)
    t_max = max(t_crit + 80.0, previous_temp_k + 40.0)

    windows = [
        (max(t_min, previous_temp_k - 40.0), min(t_max, previous_temp_k + 20.0)),
        (t_min, t_max),
    ]

    bracket = None
    for lo, hi in windows:
        if hi <= lo:
            continue
        prev_t = None
        prev_r = None
        for i in range(301):
            t = lo + (hi - lo) * i / 300
            r = tank_energy_residual_general(
                fluid, t, mass_kg, volume_m3, target_total_u_j
            )
            if not math.isfinite(r):
                continue
            if abs(r) < 1e-7:
                return t
            if prev_r is not None and r * prev_r < 0.0:
                bracket = (prev_t, t)
                break
            prev_t, prev_r = t, r
        if bracket is not None:
            break

    if bracket is None:
        raise ThermoError(
            f"Could not solve rigid-tank state for {fluid}: "
            f"m={mass_kg:.6g} kg, V={volume_m3:.6g} m^3, U={target_total_u_j:.6g} J."
        )

    lo, hi = bracket
    r_lo = tank_energy_residual_general(fluid, lo, mass_kg, volume_m3, target_total_u_j)

    for _ in range(sim.tank_solve_max_iterations):
        mid = 0.5 * (lo + hi)
        r_mid = tank_energy_residual_general(fluid, mid, mass_kg, volume_m3, target_total_u_j)
        if abs(r_mid) < 1e-7 or (hi - lo) < sim.tank_temp_tol_k:
            return mid
        if r_lo * r_mid <= 0.0:
            hi = mid
        else:
            lo = mid
            r_lo = r_mid

    return 0.5 * (lo + hi)


def flash_tank_state_from_m_U_V(
    fluid, mass_kg, total_internal_energy_j, volume_m3, time_s, previous_temp_k, sim
):
    """Flash one equilibrium tank state directly from the conserved variables m, U, V.

    Using one D-U equation-of-state flash on both sides of saturation avoids making
    the transient integrator choose between two separate pressure formulas.  The
    older temperature/root solve remains as a fallback for unusual CoolProp states.
    """
    if mass_kg <= 0.0 or volume_m3 <= 0.0:
        raise ThermoError("Tank mass and volume must be positive.")

    rho = mass_kg / volume_m3
    specific_u = total_internal_energy_j / mass_kg

    try:
        temp_k = PropsSI("T", "D", rho, "U", specific_u, fluid)
        pressure_pa = PropsSI("P", "D", rho, "U", specific_u, fluid)
        quality = PropsSI("Q", "D", rho, "U", specific_u, fluid)

        if not (math.isfinite(temp_k) and math.isfinite(pressure_pa)):
            raise ValueError("non-finite D-U flash result")

        # CoolProp returns a sentinel outside the saturation dome.  Preserve the
        # existing public convention: -1 compressed liquid, +1 vapor-only.
        if math.isfinite(quality) and 0.0 <= quality <= 1.0:
            vapor_mass = quality * mass_kg
            liquid_mass = mass_kg - vapor_mass
            state_quality = quality
        else:
            t_crit = PropsSI("Tcrit", fluid)
            if temp_k < t_crit:
                rho_l = PropsSI("D", "T", temp_k, "Q", 0, fluid)
                is_compressed_liquid = rho >= rho_l
            else:
                is_compressed_liquid = rho >= PropsSI("rhocrit", fluid)

            if is_compressed_liquid:
                state_quality = -1.0
                liquid_mass = mass_kg
                vapor_mass = 0.0
            else:
                state_quality = 1.0
                liquid_mass = 0.0
                vapor_mass = mass_kg

        return TankState(
            time_s=time_s,
            total_mass_kg=mass_kg,
            total_internal_energy_j=total_internal_energy_j,
            temp_k=temp_k,
            pressure_pa=pressure_pa,
            quality=state_quality,
            liquid_mass_kg=liquid_mass,
            vapor_mass_kg=vapor_mass,
            control_volume_m3=volume_m3,
        )
    except Exception:
        temp_k = solve_tank_temperature_general(
            fluid, mass_kg, volume_m3, total_internal_energy_j, previous_temp_k, sim
        )
        state = equilibrium_state_from_T_m_V(
            fluid, temp_k, mass_kg, volume_m3, time_s=time_s
        )
        state.total_internal_energy_j = total_internal_energy_j
        return state


def activate_downstream_vapor_volume(tank_cfg, state, sim):
    """
    Add first-pass feed/regen vapor storage once the dip tube is dry.

    The added volume is initialized at the current tank vapor density and
    specific internal energy. This preserves pressure and temperature at the
    mode switch while accounting for vapor already occupying the downstream
    plumbing. It intentionally does not model residual liquid holdup.
    """
    extra_volume = max(tank_cfg.downstream_vapor_volume_m3, 0.0)
    if state.downstream_volume_active or extra_volume <= 0.0:
        return state
    if state.liquid_mass_kg > tank_cfg.minimum_liquid_mass_kg:
        return state

    base_volume = max(state.control_volume_m3, tank_cfg.tank_volume_m3)
    rho = state.total_mass_kg / base_volume
    specific_u = state.total_internal_energy_j / state.total_mass_kg
    extra_mass = rho * extra_volume
    expanded_volume = base_volume + extra_volume
    expanded_mass = state.total_mass_kg + extra_mass
    expanded_u = state.total_internal_energy_j + extra_mass * specific_u

    expanded = flash_tank_state_from_m_U_V(
        tank_cfg.fluid,
        expanded_mass,
        expanded_u,
        expanded_volume,
        time_s=state.time_s,
        previous_temp_k=state.temp_k,
        sim=sim,
    )
    expanded.downstream_volume_active = True
    return expanded


def outlet_enthalpy(tank_cfg, state):
    """Enthalpy of liquid or vapor leaving the dip tube at the current state."""
    if not state.downstream_volume_active and state.quality < 0.0:
        rho = state.total_mass_kg / state.control_volume_m3
        return PropsSI("H", "T", state.temp_k, "D", rho, tank_cfg.fluid)

    if (
        not state.downstream_volume_active
        and state.liquid_mass_kg > tank_cfg.minimum_liquid_mass_kg
    ):
        return PropsSI("H", "T", state.temp_k, "Q", 0, tank_cfg.fluid)

    # After dryout, use the actual vapor state so tank cooling follows the
    # conserved mass/energy balance rather than an imposed temperature decay.
    t_crit = PropsSI("Tcrit", tank_cfg.fluid)
    if state.temp_k < t_crit:
        return PropsSI("H", "T", state.temp_k, "Q", 1, tank_cfg.fluid)
    rho = state.total_mass_kg / state.control_volume_m3
    return PropsSI("H", "T", state.temp_k, "D", rho, tank_cfg.fluid)


def advance_tank(tank_cfg, state, mdot_kg_s, dt_s, sim):
    if mdot_kg_s <= 0.0:
        mass_out = 0.0
    elif (
        not state.downstream_volume_active
        and state.liquid_mass_kg > tank_cfg.minimum_liquid_mass_kg
    ):
        mass_out = min(mdot_kg_s * dt_s, state.liquid_mass_kg)
    else:
        # Retain a tiny positive inventory so the EOS flash remains defined.
        available_vapor = max(state.total_mass_kg - 1e-9, 0.0)
        mass_out = min(mdot_kg_s * dt_s, available_vapor)

    h_out = outlet_enthalpy(tank_cfg, state)

    ambient_k = f_to_k(tank_cfg.ambient_temp_f)
    q_in = tank_cfg.ua_w_per_k * (ambient_k - state.temp_k) * dt_s

    new_mass = state.total_mass_kg - mass_out
    new_u_total = state.total_internal_energy_j - mass_out * h_out + q_in

    if new_mass <= 0.0:
        raise ThermoError(f"{tank_cfg.name}: tank mass became non-positive")

    new_state = flash_tank_state_from_m_U_V(
        tank_cfg.fluid, new_mass, new_u_total, state.control_volume_m3,
        time_s=state.time_s + dt_s, previous_temp_k=state.temp_k, sim=sim
    )
    new_state.downstream_volume_active = state.downstream_volume_active
    return new_state


def initialize_tank(cfg):
    state = equilibrium_state_from_T_m_V(
        cfg.fluid, f_to_k(cfg.initial_temp_f), cfg.initial_total_mass_kg,
        cfg.tank_volume_m3, time_s=0.0
    )

    if state.quality < 0.0:
        print(
            f"{cfg.name}: starting as compressed liquid at {cfg.initial_temp_f:.1f} F, "
            f"P={state.pressure_pa / PSI_TO_PA:.3f} psia."
        )
    return state


def minimum_choked_chamber_pressure_pa(sim):
    """Lowest chamber pressure retained in the first-pass combusting-tail model."""
    gamma = sim.chamber_gamma
    critical_back_ratio = (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))
    return sim.ambient_pressure_psia * PSI_TO_PA / critical_back_ratio


def solve_tail_operating_point(fuel, ox, fuel_state, ox_state, sim):
    """
    Solve quasi-steady chamber pressure during mixed liquid/vapor tail-off.

    Chamber response is millisecond-scale compared with tank blowdown, so the
    tail uses mdot_f(Pc) + mdot_ox(Pc) = Pc*A_t/c*(Pc,O/F). Delivered gas-gas
    c* is interpolated inside every root evaluation, so chamber pressure, feed
    flow, mixture ratio, and combustion performance remain coupled. This avoids
    integrating a stiff chamber ODE at the 0.01 s tank timestep.
    """
    p_lo = minimum_choked_chamber_pressure_pa(sim)
    p_hi = min(fuel_state.pressure_pa, ox_state.pressure_pa) * (1.0 - 1e-9)
    if p_hi <= p_lo:
        return None

    throat_area_m2 = sim.throat_area_in2 * IN2_TO_M2

    def evaluate(chamber_pressure_pa):
        fuel_flow = solve_side_flow(fuel, fuel_state, chamber_pressure_pa, sim, model="dyer")
        ox_flow = solve_side_flow(ox, ox_state, chamber_pressure_pa, sim, model="dyer")
        if fuel_flow["mdot"] <= 0.0 or ox_flow["mdot"] <= 0.0:
            return -float("inf"), fuel_flow, ox_flow, 0.0, None
        of_ratio = ox_flow["mdot"] / fuel_flow["mdot"]
        performance = lookup_delivered_performance(
            sim,
            "gas-gas_298K",
            chamber_pressure_pa / PSI_TO_PA,
            of_ratio,
        )
        nozzle_mdot = (
            chamber_pressure_pa
            * throat_area_m2
            / performance["estimated_cstar_m_s"]
        )
        residual = fuel_flow["mdot"] + ox_flow["mdot"] - nozzle_mdot
        return residual, fuel_flow, ox_flow, nozzle_mdot, performance

    f_lo, fuel_lo, ox_lo, nozzle_lo, performance_lo = evaluate(p_lo)
    if (
        f_lo <= 0.0
        or fuel_lo["mdot"] <= sim.feed_tol_kg_s
        or ox_lo["mdot"] <= sim.feed_tol_kg_s
    ):
        return None

    f_hi, _, _, _, _ = evaluate(p_hi)
    if f_hi > 0.0:
        raise RuntimeError("Could not bracket the tail-off chamber-pressure root")

    lo = p_lo
    hi = p_hi
    fuel_mid = fuel_lo
    ox_mid = ox_lo
    nozzle_mid = nozzle_lo
    performance_mid = performance_lo
    mid = lo
    for _ in range(sim.chamber_solve_max_iterations):
        mid = 0.5 * (lo + hi)
        f_mid, fuel_mid, ox_mid, nozzle_mid, performance_mid = evaluate(mid)
        if abs(f_mid) <= sim.feed_tol_kg_s or (hi - lo) <= sim.chamber_pressure_tol_pa:
            break
        if f_mid > 0.0:
            lo = mid
        else:
            hi = mid

    if (
        fuel_mid["mdot"] <= sim.feed_tol_kg_s
        or ox_mid["mdot"] <= sim.feed_tol_kg_s
    ):
        return None
    return mid, fuel_mid, ox_mid, nozzle_mid, performance_mid

#Solve flow without assuming Pc
def solve_liquid_operating_point(fuel, ox, fuel_state, ox_state, sim):
    """Single-unknown Pc solve (injector supply = nozzle demand) using the Newton-Raphson method."""

    p_lo = minimum_choked_chamber_pressure_pa(sim)
    p_hi = min(fuel_state.pressure_pa, ox_state.pressure_pa) * (1.0 - 1e-9)
    if p_hi <= p_lo:
        #liquid phase runout
        return None

    At = sim.throat_area_in2 * IN2_TO_M2
    cache = {}

    def evaluate(pc):
        """Returns (residual, fuel_flow, ox_flow, nozzle_mdot, performance)."""
        if pc in cache:
            return cache[pc]

        f = solve_side_flow(fuel, fuel_state, pc, sim, model="dyer")
        o = solve_side_flow(ox, ox_state, pc, sim, model="dyer")

        if f["mdot"] <= sim.feed_tol_kg_s or o["mdot"] <= sim.feed_tol_kg_s:
            # One side has stopped flowing: no combustion, so O/F is undefined.
            # Return a finite negative residual (brentq cannot handle -inf)
            # that still says "demand exceeds supply".
            nozzle = pc * At / sim.cstar_m_s
            out = (-nozzle, f, o, nozzle, None)
        else:
            perf = lookup_delivered_performance(
                sim, "liquid-liquid_298K", pc / PSI_TO_PA, o["mdot"] / f["mdot"]
            )
            nozzle = pc * At / perf["estimated_cstar_m_s"]
            out = (f["mdot"] + o["mdot"] - nozzle, f, o, nozzle, perf)

        cache[pc] = out
        return out

    residual = lambda pc: evaluate(pc)[0]

    # Bracket check: supply must beat demand at p_lo, and lose at p_hi.
    r_lo, _, _, _, perf_lo = evaluate(p_lo)
    if r_lo <= 0.0 or perf_lo is None:
        return None          # cannot sustain even the minimum Pc -> hand off to tail mode

    r_hi = evaluate(p_hi)[0]
    if r_hi > 0.0:
        raise RuntimeError("Could not bracket liquid-mode chamber-pressure root")
    # use a root-finding method to converge on the actual pc for the given conditions
    pc_root = brentq(
        residual,
        p_lo,
        p_hi,
        xtol=sim.chamber_pressure_tol_pa,   # Pa
        rtol=1e-10,
        maxiter=sim.chamber_solve_max_iterations,
    )

    _, f, o, nozzle, perf = evaluate(pc_root)
    if perf is None:
        return None
    return pc_root, f, o, nozzle, perf


# -----------------------------------------------------------------------------
# Full transient
# -----------------------------------------------------------------------------



def simulate(fuel, ox, sim):
    design_pc_pa = sim.chamber_pressure_psia * PSI_TO_PA

    fuel_state = initialize_tank(fuel.tank)
    ox_state = initialize_tank(ox.tank)

    # Fuel hardware is not resized. Solve the actual initial fuel flow first.
    initial_fuel = solve_side_flow(fuel, fuel_state, design_pc_pa, sim, model="dyer")

    # Size the separate N2O sharp-edge orifice from the ACTUAL fuel flow so the
    # initial operating point lands on the requested O/F. The requested total
    # mdot is now only a reference/check; one oxidizer-side design variable
    # cannot independently force both O/F and total mdot.
    target_fuel_mdot = initial_fuel["mdot"]
    target_ox_mdot = sim.target_of * target_fuel_mdot

    solved_orifice_in, initial_ox = size_initial_oxidizer_orifice(
        ox, ox_state, design_pc_pa, target_ox_mdot, sim
    )

    achieved_total = initial_fuel["mdot"] + initial_ox["mdot"]
    achieved_of = initial_ox["mdot"] / initial_fuel["mdot"] if initial_fuel["mdot"] > 0.0 else float("nan")

    print("\nINITIAL DESIGN POINT")
    print(f"Initial Pc (vestigial):                      {sim.chamber_pressure_psia:.3f} psia")
    print(f"Requested O/F:                 {sim.target_of:.6f}")
    print(f"Requested total mdot (ref):    {sim.target_total_mdot_kg_s:.6f} kg/s")
    print(f"Initial fuel Dyer flow:        {initial_fuel['mdot']:.6f} kg/s")
    print(f"O/F-based oxidizer target:     {target_ox_mdot:.6f} kg/s")
    print(f"Solved N2O sharp orifice:      {solved_orifice_in:.6f} in")
    print(f"Sized oxidizer Dyer flow:      {initial_ox['mdot']:.6f} kg/s")
    print(f"Achieved initial total mdot:   {achieved_total:.6f} kg/s")
    print(f"Achieved initial O/F:          {achieved_of:.6f}")

    total_error = achieved_total - sim.target_total_mdot_kg_s
    if abs(total_error) > 5e-4:
        print("\nNOTE:")
        print("The N2O sharp-edge orifice is sized to hit the requested O/F using the actual")
        print("initial fuel Dyer flow. Total mdot is therefore an achieved output, not a second")
        print("independent sizing target, because only the oxidizer-side orifice is being changed.")

    rows: List[Dict[str, float]] = []
    n_steps = int(math.ceil(sim.max_time_s / sim.dt_s))
    tail_mode = False
    current_pc_pa = design_pc_pa
    dyer_performance = None

    for step in range(n_steps + 1):
        t = fuel_state.time_s

        if step % max(sim.progress_every_steps, 1) == 0:
            pct = 100.0 * step / max(n_steps, 1)
            print(
                f"Transient progress: step {step}/{n_steps} ({pct:5.1f}%), "
                f"t={t:.3f} s",
                flush=True,
            )

        # Once a dip tube is dry, include the downstream line/regen vapor volume
        # without modifying any earlier liquid Dyer state.
        if fuel_state.liquid_mass_kg <= fuel.tank.minimum_liquid_mass_kg:
            fuel_state = activate_downstream_vapor_volume(fuel.tank, fuel_state, sim)
            tail_mode = True
        if ox_state.liquid_mass_kg <= ox.tank.minimum_liquid_mass_kg:
            ox_state = activate_downstream_vapor_volume(ox.tank, ox_state, sim)
            tail_mode = True

        if tail_mode:
            tail_solution = solve_tail_operating_point(
                fuel, ox, fuel_state, ox_state, sim
            )
            if tail_solution is None:
                print(f"Combusting vapor tail ended at t={t:.4f} s")
                break
            (
                current_pc_pa,
                fuel_dyer,
                ox_dyer,
                nozzle_mdot,
                dyer_performance,
            ) = tail_solution
        else:
            liquid_solution = solve_liquid_operating_point(fuel, ox, fuel_state, ox_state, sim)
            if liquid_solution is None:
                tail_mode = True
                tail_solution = solve_tail_operating_point(fuel, ox, fuel_state, ox_state, sim)
                if tail_solution is None:
                    print(f"Combusting tail ended at t={t:.4f} s")
                    break
                (current_pc_pa, fuel_dyer, ox_dyer,
                 nozzle_mdot, dyer_performance) = tail_solution
            else:
                (current_pc_pa, fuel_dyer, ox_dyer,
                 nozzle_mdot, dyer_performance) = liquid_solution


            # If 400 psia can no longer be sustained, enter the coupled tail
            # solve rather than terminating flow at the design pressure.
            if (
                fuel_dyer["mdot"] <= sim.feed_tol_kg_s
                or ox_dyer["mdot"] <= sim.feed_tol_kg_s
            ):
                tail_mode = True
                tail_solution = solve_tail_operating_point(
                    fuel, ox, fuel_state, ox_state, sim
                )
                if tail_solution is None:
                    print(f"Combusting tail ended at t={t:.4f} s")
                    break
                (
                    current_pc_pa,
                    fuel_dyer,
                    ox_dyer,
                    nozzle_mdot,
                    dyer_performance,
                ) = tail_solution
            else:
                nozzle_mdot = fuel_dyer["mdot"] + ox_dyer["mdot"]

        # Independent pure-model comparison cases at the same current tank states.
        fuel_spi = solve_side_flow(fuel, fuel_state, current_pc_pa, sim, model="spi")
        ox_spi = solve_side_flow(ox, ox_state, current_pc_pa, sim, model="spi")
        fuel_hem = solve_side_flow(fuel, fuel_state, current_pc_pa, sim, model="hem")
        ox_hem = solve_side_flow(ox, ox_state, current_pc_pa, sim, model="hem")

        mdot_f = fuel_dyer["mdot"]
        mdot_o = ox_dyer["mdot"]
        mdot_total = mdot_f + mdot_o
        of_ratio = mdot_o / mdot_f if mdot_f > 0.0 else float("nan")


        total_spi = fuel_spi["mdot"] + ox_spi["mdot"]
        total_hem = fuel_hem["mdot"] + ox_hem["mdot"]
        total_dyer = mdot_total

        performance_phase_case = (
            "gas-gas_298K" if tail_mode else "liquid-liquid_298K"
        )
        pc_psia = current_pc_pa / PSI_TO_PA

        if dyer_performance is None or dyer_performance["phase_case"] != performance_phase_case:
            dyer_performance = lookup_delivered_performance(
                sim, performance_phase_case, pc_psia, of_ratio
            )

        spi_of = (
            ox_spi["mdot"] / fuel_spi["mdot"]
            if fuel_spi["mdot"] > sim.feed_tol_kg_s
            and ox_spi["mdot"] > sim.feed_tol_kg_s
            else of_ratio
        )
        hem_of = (
            ox_hem["mdot"] / fuel_hem["mdot"]
            if fuel_hem["mdot"] > sim.feed_tol_kg_s
            and ox_hem["mdot"] > sim.feed_tol_kg_s
            else of_ratio
        )
        spi_performance = lookup_delivered_performance(
            sim, performance_phase_case, pc_psia, spi_of
        )
        hem_performance = lookup_delivered_performance(
            sim, performance_phase_case, pc_psia, hem_of
        )

        # FLAG
        # Solve pressure, temperature, velocity at a specific point of given area along the thrust chamber using isentropic flow equations
        stagnation_temp = 2800 #first pass estimate, will be solved dynamically
        exhaust_area = sim.throat_area_in2 * IN2_TO_M2 * sim.expansion_ratio
        _, exhaust_pressure, exhaust_temperature, exhaust_velocity = solve_machproperties(exhaust_area, mdot_total, of_ratio, current_pc_pa, stagnation_temp, dyer_performance["estimated_isp_s"] * G0, "supersonic")

        #thrust_spi_n = total_spi * solve_ve(spi_performance["estimated_isp_s"] * G0, total_spi, current_pc_pa, sim.throat_area_in2)[0]
        #thrust_hem_n = total_hem * solve_ve(hem_performance["estimated_isp_s"] * G0, total_hem, current_pc_pa, sim.throat_area_in2)[0]
        #thrust_dyer_n = total_dyer * solve_ve(dyer_performance["estimated_isp_s"] * G0, total_dyer, current_pc_pa, sim.throat_area_in2)[0]

        # Exhaust velocity is calculated only from dyer flow, making the other two slightly innacurate.  Idrk tbh.
        thrust_spi_n = total_spi * exhaust_velocity + exhaust_area * (exhaust_pressure - sim.ambient_pressure_psia * 6895)
        thrust_hem_n = total_hem * exhaust_velocity + exhaust_area * (exhaust_pressure - sim.ambient_pressure_psia * 6895)
        thrust_dyer_n = total_dyer * exhaust_velocity + exhaust_area * (exhaust_pressure - sim.ambient_pressure_psia * 6895)

        massflow_threshold = solve_ve(hem_performance["estimated_isp_s"] * G0, total_hem, current_pc_pa, sim.throat_area_in2)[1]

        #OLD THRUST CALCS
        #thrust_spi_n = total_spi * spi_performance["estimated_isp_s"] * G0
        #thrust_hem_n = total_hem * hem_performance["estimated_isp_s"] * G0
        #thrust_dyer_n = total_dyer * dyer_performance["estimated_isp_s"] * G0

        rows.append({
            "time_s": t,
            "chamber_pressure_psia": current_pc_pa / PSI_TO_PA,

            "fuel_tank_temp_f": k_to_f(fuel_state.temp_k),
            "fuel_tank_pressure_psia": fuel_state.pressure_pa / PSI_TO_PA,
            "fuel_total_mass_kg": fuel_state.total_mass_kg,
            "fuel_liquid_mass_kg": fuel_state.liquid_mass_kg,
            "fuel_vapor_mass_kg": fuel_state.vapor_mass_kg,
            "fuel_flow_regime": fuel_dyer["flow_regime"],
            "fuel_dyer_mdot_kg_s": mdot_f,
            "fuel_spi_mdot_kg_s": fuel_spi["mdot"],
            "fuel_hem_mdot_kg_s": fuel_hem["mdot"],
            "fuel_injector_inlet_psia": fuel_dyer["injector_inlet_pressure_pa"] / PSI_TO_PA,
            "fuel_dp_regen_psi": fuel_dyer["dp_regen_pa"] / PSI_TO_PA,

            "ox_tank_temp_f": k_to_f(ox_state.temp_k),
            "ox_tank_pressure_psia": ox_state.pressure_pa / PSI_TO_PA,
            "ox_total_mass_kg": ox_state.total_mass_kg,
            "ox_liquid_mass_kg": ox_state.liquid_mass_kg,
            "ox_vapor_mass_kg": ox_state.vapor_mass_kg,
            "ox_flow_regime": ox_dyer["flow_regime"],
            "ox_dyer_mdot_kg_s": mdot_o,
            "ox_spi_mdot_kg_s": ox_spi["mdot"],
            "ox_hem_mdot_kg_s": ox_hem["mdot"],
            "ox_injector_inlet_psia": ox_dyer["injector_inlet_pressure_pa"] / PSI_TO_PA,
            "ox_dp_orifice_psi": ox_dyer["dp_orifice_pa"] / PSI_TO_PA,
            "ox_dp_regen_psi": ox_dyer["dp_regen_pa"] / PSI_TO_PA,

            "of_ratio": of_ratio,
            "performance_phase_case": performance_phase_case,
            "dyer_estimated_isp_s": dyer_performance["estimated_isp_s"],
            "dyer_estimated_cstar_m_s": dyer_performance["estimated_cstar_m_s"],
            "spi_estimated_isp_s": spi_performance["estimated_isp_s"],
            "spi_estimated_cstar_m_s": spi_performance["estimated_cstar_m_s"],
            "hem_estimated_isp_s": hem_performance["estimated_isp_s"],
            "hem_estimated_cstar_m_s": hem_performance["estimated_cstar_m_s"],
            "ox_orifice_diameter_in": ox.restrictions.orifice_diameter_in,
            "total_dyer_mdot_kg_s": total_dyer,
            "total_spi_mdot_kg_s": total_spi,
            "total_hem_mdot_kg_s": total_hem,
            "chamber_nozzle_mdot_kg_s": nozzle_mdot,
            "massflow_threshold" : massflow_threshold,
            "exhaust_velocity" : exhaust_velocity,
            "exhaust_pressure" : exhaust_pressure,
            "exhaust_temperature": exhaust_temperature,

            "thrust_dyer_n": thrust_dyer_n,
            "thrust_spi_n": thrust_spi_n,
            "thrust_hem_n": thrust_hem_n,
            "thrust_dyer_lbf": thrust_dyer_n / 4.4482216153,
            "thrust_spi_lbf": thrust_spi_n / 4.4482216153,
            "thrust_hem_lbf": thrust_hem_n / 4.4482216153,
        })

        if t >= sim.max_time_s:
            break

        try:
            # Tank depletion follows Dyer only.
            fuel_state = advance_tank(fuel.tank, fuel_state, mdot_f, sim.dt_s, sim)
            ox_state = advance_tank(ox.tank, ox_state, mdot_o, sim.dt_s, sim)
            dyer_performance = None
        except ThermoError as exc:
            print(f"Stopping transient at t={t:.4f} s: {exc}")
            break

    return rows





# -----------------------------------------------------------------------------
# Build the plotted firing envelope:
# instantaneous startup -> feed transient -> chamber blowdown tail-off
# -----------------------------------------------------------------------------
def solve_ve(vt, total_mass_flow, pc, at):
    gamma = SIM.chamber_gamma #REVISE THIS VALUE
    #Define a hard line between sonic and subsonic flow regimes.  Calculate the new exhaust velocity assuming
    at = at / 1550 #convert to m^2
    massflow_threshold = (at * pc) / vt
    if total_mass_flow < massflow_threshold:
        ve = vt / 4.79 # expansion ratio of 4.79
    else:
        ve = vt

    #Also solve chamber exhaust pressure bv u can
    #pe = pow(pc * (1 + (gamma-1) * (M**2) / 2), -1 * gamma / (gamma - 1)

    return ve, massflow_threshold


# Function to return the RHS of the area mach equation
def f(M, gamma):
    result = pow(1 + (gamma - 1) * (M**2) / 2, (gamma + 1) / (2 * (gamma - 1))) /  M
    return result

# First derivative of the area mach eqn
def dfdm(M, gamma):
    result= f(M, gamma) * ((gamma + 1) * M / (2 * (1 + (gamma - 1) * M**2 / 2)) - 1 / M)
    return result

"""Note that this root-finding method assumes which regime (subsonic or supersonic) the fluid is in.  This assumption must be validated by the chamber geometry, in an iterative model"""
"""Takes inputs of:
- Cross-sectional area of the engine section being analyzed
- Total system mass flow
- O/F Ratio
- Chamber stagnation pressure
- Chamber stagnation temperature
- Calculated c* for current conditions (found via lookup from CEA table)
- Expected fluid flow regime ("subsonic" or "supersonic")
"""
def solve_machproperties(a, total_mass_flow, OFratio, pc, tc, c_star, expected_condition):
    gamma = SIM.chamber_gamma
    #solve the LHS of the isentropic flow with respect to area equation
    a_star = (c_star * total_mass_flow) / pc
    a_ratio = a / a_star

    # If a <= a_star, assume exactly mach 1 (this is out of the bounds of the isentropic flow equations)
    # Note: a=a_star does correspond to exactly mach 1
    if a_ratio <= 1:
        #raise RuntimeError("Area Ratio is undescribed by mach equation")
        mach_number = 1
        pressure = pc * pow((1 + (gamma - 1) * (mach_number ** 2) / 2), -1 * gamma / (gamma - 1))
        temperature = tc * pow((1 + (gamma - 1) * (mach_number ** 2) / 2), -1)
        MOLAR_MASS = 0.0255  # kg/mol
        velocity = np.sqrt(gamma * (8.31446261815324 / MOLAR_MASS) * temperature) * mach_number

    LHS = a_ratio * pow( (gamma + 1)/2, (gamma + 1) / (2* gamma - 2))

    # Make an initial guess of the mach number, depending on the expected regime
    if expected_condition == "subsonic":
        guess = .5
    elif expected_condition == "supersonic":
        guess = 2

    num_iterations = 0
    # Use Newton-Raphson to converge on the mach number root for the appropriate regime
    while abs(f(guess, gamma) - LHS) > 1e-6:
        if num_iterations > 15:
            raise RuntimeError("Newton-Raphson did not converge: check area ratio and regime")
        old_guess = guess
        guess = old_guess - (f(old_guess, gamma) - LHS) / dfdm(old_guess, gamma)
        num_iterations += 1
        if expected_condition == "supersonic":
            guess = max(guess, 1.001)
        elif expected_condition == "subsonic":
            guess = min(max(guess, 1e-4), 0.999)

        else:
            raise ValueError("expected_condition must be 'subsonic' or 'supersonic'")

    mach_number = guess

    # Now that we have the mach number at this point, we can easily solve for the Pressure, Temperature, and Velocity
    pressure = pc * pow((1 + (gamma - 1) * (mach_number ** 2) / 2), -1 * gamma / (gamma - 1))
    temperature = tc * pow((1 + (gamma - 1) * (mach_number ** 2) / 2), -1)
    MOLAR_MASS = 0.0255  # kg/mol
    velocity = np.sqrt(gamma * (8.31446261815324 / MOLAR_MASS) * temperature) * mach_number

    return mach_number, pressure, temperature, velocity



def chamber_blowdown_time_constant_s(sim, cstar_m_s=None):
    """
    Return the ideal-gas, choked-nozzle chamber blowdown time constant.

    For constant gas properties, c* gives R*T through

        c* = sqrt(R*T/gamma) * ((gamma + 1)/2)^((gamma + 1)/(2*(gamma - 1)))

    and an emptying chamber obeys dP/dt = -P/tau, where

        tau = V*c* / (R*T*A_t).

    This is intentionally a first-pass chamber-only model. It excludes trapped
    feed volume, residual combustion chemistry, and heat transfer.
    """
    gamma = sim.chamber_gamma
    if gamma <= 1.0:
        raise ValueError("chamber_gamma must be greater than 1")
    if cstar_m_s is None:
        cstar_m_s = sim.cstar_m_s
    if cstar_m_s <= 0.0:
        raise ValueError("cstar_m_s must be positive")

    gamma_factor = ((gamma + 1.0) / 2.0) ** (
        (gamma + 1.0) / (2.0 * (gamma - 1.0))
    )
    gas_rt = gamma * (cstar_m_s / gamma_factor) ** 2
    chamber_volume_m3 = sim.chamber_volume_in3 * IN3_TO_M3
    throat_area_m2 = sim.throat_area_in2 * IN2_TO_M2
    if chamber_volume_m3 <= 0.0 or throat_area_m2 <= 0.0:
        raise ValueError("chamber volume and throat area must be positive")
    return chamber_volume_m3 * cstar_m_s / (gas_rt * throat_area_m2)


def add_first_pass_chamber_tailoff(df, sim):
    """
    Replace the artificial vertical shutdown with a calculated chamber blowdown.

    The feed-system solution is retained through the last point at which both
    propellants flow. After that point, propellant inflow is set to zero and the
    chamber pressure, nozzle flow, and thrust decay exponentially. The decay
    time constant comes from chamber volume, throat area, c*, and gamma.
    """
    import pandas as pd

    burning = (
        (df["fuel_dyer_mdot_kg_s"] > sim.feed_tol_kg_s)
        & (df["ox_dyer_mdot_kg_s"] > sim.feed_tol_kg_s)
    )
    if not bool(burning.any()):
        result = df.copy()
        result["phase"] = "no sustained combustion"
        return result

    last_burning_index = burning[burning].index[-1]
    result = df.loc[:last_burning_index].copy().reset_index(drop=True)
    result["phase"] = "liquid/two-phase transient"
    vapor_mask = (
        (result["fuel_flow_regime"] == "vapor")
        | (result["ox_flow_regime"] == "vapor")
    )
    result.loc[vapor_mask, "phase"] = "tank/feed vapor blowdown"
    result.loc[result.index[0], "phase"] = "initial steady-state point"

    last = result.iloc[-1].copy()
    final_cstar_m_s = float(last.get("dyer_estimated_cstar_m_s", sim.cstar_m_s))
    tau_s = chamber_blowdown_time_constant_s(sim, final_cstar_m_s)
    points_per_tau = max(int(sim.tailoff_points_per_tau), 2)
    tail_dt_s = min(sim.dt_s, tau_s / points_per_tau)
    duration_s = max(float(sim.tailoff_e_foldings), 1.0) * tau_s
    n_tail_steps = max(2, int(math.ceil(duration_s / tail_dt_s)))

    cutoff_time_s = float(last["time_s"])
    pc0_psia = max(float(last["chamber_pressure_psia"]), sim.ambient_pressure_psia)
    pc_gauge0_psia = pc0_psia - sim.ambient_pressure_psia
    nozzle_mdot0 = max(float(last["total_dyer_mdot_kg_s"]), 0.0)

    tail_rows = []
    for i in range(1, n_tail_steps + 1):
        elapsed_s = min(i * tail_dt_s, duration_s)
        decay = math.exp(-elapsed_s / tau_s)
        row = last.copy()
        row["time_s"] = cutoff_time_s + elapsed_s
        row["phase"] = "chamber blowdown tail-off"
        row["chamber_pressure_psia"] = sim.ambient_pressure_psia + pc_gauge0_psia * decay

        # Feed flow has ended; the remaining hot chamber inventory exits through
        # the throat. Tank states remain at their last solved values.
        for col in (
            "fuel_dyer_mdot_kg_s", "fuel_spi_mdot_kg_s", "fuel_hem_mdot_kg_s",
            "ox_dyer_mdot_kg_s", "ox_spi_mdot_kg_s", "ox_hem_mdot_kg_s",
            "total_dyer_mdot_kg_s", "total_spi_mdot_kg_s", "total_hem_mdot_kg_s",
        ):
            row[col] = 0.0
        row["of_ratio"] = float("nan")
        row["chamber_nozzle_mdot_kg_s"] = nozzle_mdot0 * decay

        for col in (
            "thrust_dyer_n", "thrust_spi_n", "thrust_hem_n",
            "thrust_dyer_lbf", "thrust_spi_lbf", "thrust_hem_lbf",
        ):
            row[col] = float(last[col]) * decay
        tail_rows.append(row)

    # End at exactly ambient pressure/zero thrust after an already negligible
    # e^-N residual so downstream tools have an unambiguous endpoint.
    tail_rows[-1]["phase"] = "chamber blowdown complete"
    tail_rows[-1]["chamber_pressure_psia"] = sim.ambient_pressure_psia
    tail_rows[-1]["chamber_nozzle_mdot_kg_s"] = 0.0
    for col in (
        "thrust_dyer_n", "thrust_spi_n", "thrust_hem_n",
        "thrust_dyer_lbf", "thrust_spi_lbf", "thrust_hem_lbf",
    ):
        tail_rows[-1][col] = 0.0

    return pd.concat([result, pd.DataFrame(tail_rows)], ignore_index=True)


def add_full_firing_envelope(df, sim):
    """
    Add an instantaneous startup point to a curve that already contains the
    calculated chamber blowdown tail-off.

    The steady-state result is the solved operating point at t = 0 for the
    specified 85 F tank states and fixed 400 psia chamber pressure.  Once mass
    leaves the tanks, the state is evolving, so the subsequent points are
    transient. We do not invent a finite steady-state duration.
    """
    import pandas as pd

    first = df.iloc[0].copy()
    zero_cols = [
        "fuel_dyer_mdot_kg_s", "ox_dyer_mdot_kg_s", "total_dyer_mdot_kg_s",
        "total_spi_mdot_kg_s", "total_hem_mdot_kg_s",
        "chamber_nozzle_mdot_kg_s",
        "thrust_dyer_n", "thrust_spi_n", "thrust_hem_n",
        "thrust_dyer_lbf", "thrust_spi_lbf", "thrust_hem_lbf",
    ]

    pieces = []

    # Instantaneous startup: zero-flow point and solved operating point share t = 0.
    startup = first.copy()
    startup["time_s"] = 0.0
    startup["phase"] = "startup"
    for col in zero_cols:
        startup[col] = 0.0
    pieces.append(startup)

    solved = df.copy()
    pieces.extend(solved.iloc[i].copy() for i in range(len(solved)))

    return pd.DataFrame(pieces).reset_index(drop=True)


def print_initial_transition_diagnostics(df):
    """Print enough information to tell whether the early drop is a code/phase-transition issue."""
    if len(df) < 2:
        return

    r0 = df.iloc[0]
    r1 = df.iloc[1]
    f0 = float(r0["thrust_dyer_lbf"])
    f1 = float(r1["thrust_dyer_lbf"])
    frac = abs(f1 - f0) / abs(f0) if abs(f0) > 1e-12 else float("nan")

    print("\nINITIAL-TO-FIRST-STEP DIAGNOSTIC")
    print(f"dt:                            {float(r1['time_s']) - float(r0['time_s']):.6f} s")
    print(f"Dyer thrust:                   {f0:.3f} -> {f1:.3f} lbf ({100.0*frac:.3f}% change)")
    print(f"Fuel tank pressure:            {float(r0['fuel_tank_pressure_psia']):.3f} -> {float(r1['fuel_tank_pressure_psia']):.3f} psia")
    print(f"Fuel tank temperature:         {float(r0['fuel_tank_temp_f']):.3f} -> {float(r1['fuel_tank_temp_f']):.3f} F")
    print(f"Fuel liquid mass:              {float(r0['fuel_liquid_mass_kg']):.6f} -> {float(r1['fuel_liquid_mass_kg']):.6f} kg")
    print(f"Ox tank pressure:              {float(r0['ox_tank_pressure_psia']):.3f} -> {float(r1['ox_tank_pressure_psia']):.3f} psia")
    print(f"Ox tank temperature:           {float(r0['ox_tank_temp_f']):.3f} -> {float(r1['ox_tank_temp_f']):.3f} F")
    print("Interpretation: t=0 is the calculated steady-state operating point. Every point after mass is removed is transient.")


def add_phase_markers(ax, end_time_s, end_label):
    """Mark startup, the transient region, and the physical/model endpoint."""
    ax.axvline(0.0, linestyle="--", linewidth=1)
    ax.axvline(end_time_s, linestyle="--", linewidth=1)

    # The initial steady-state solution is a point, not a finite time interval.
    ax.annotate(
        "Startup / initial steady-state point", xy=(0.0, 1.0),
        xycoords=("data", "axes fraction"), xytext=(5, -4),
        textcoords="offset points", ha="left", va="top", fontsize=9,
    )

    if end_time_s > 0.0:
        ax.text(
            0.5 * end_time_s, 0.985, "Transient / natural tail-off",
            transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=9,
        )

    ax.annotate(
        end_label, xy=(end_time_s, 1.0), xycoords=("data", "axes fraction"),
        xytext=(-4, -4), textcoords="offset points", ha="right", va="top", fontsize=9,
    )
    ax.set_xlim(0.0, end_time_s)


# -----------------------------------------------------------------------------
# Run + save requested plots
# -----------------------------------------------------------------------------
def main():
    import pandas as pd
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from pathlib import Path
    OFratio = 5

    FUEL_SIDE = PropellantSideConfig(FUEL_TANK, FUEL_INJECTOR, FUEL_RESTRICTIONS)
    OX_SIDE = PropellantSideConfig(OX_TANK, OX_INJECTOR, OX_RESTRICTIONS)
    rows = simulate(FUEL_SIDE, OX_SIDE, SIM)
    if not rows:
        print("No simulation rows produced.")
        return

    output_dir = Path.home() / "Downloads"
    output_dir.mkdir(parents=True, exist_ok=True)

    df_transient = pd.DataFrame(rows)
    print_initial_transition_diagnostics(df_transient)
    df_with_tailoff = add_first_pass_chamber_tailoff(df_transient, SIM)
    end_time_s = float(df_with_tailoff["time_s"].iloc[-1])
    end_label = "Chamber blowdown complete"
    df = add_full_firing_envelope(df_with_tailoff, SIM)
    csv_path = output_dir / "pliq_transient_results.csv"
    df.to_csv(csv_path, index=False)

    # 1) Mass-flow plot: fuel, oxidizer, and total Dyer flow.
    fig, ax = plt.subplots()
    ax.plot(df["time_s"], df["fuel_dyer_mdot_kg_s"], label="Ethane Dyer")
    ax.plot(df["time_s"], df["ox_dyer_mdot_kg_s"], label="N2O Dyer")
    ax.plot(df["time_s"], df["total_dyer_mdot_kg_s"], label="Total feed Dyer")
    #ax.plot(df["time_s"], df["chamber_nozzle_mdot_kg_s"], "--", label="Nozzle outflow")
    ax.plot(df["time_s"], df["massflow_threshold"], linestyle='--', label='Sonic Flow Threshold')
    #plt.axhline(y=1.97, color='r', linestyle='--', linewidth=2, label='Sonic Flow Threshold')
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Mass flow [kg/s]")
    ax.set_title(f"Mass Flow at {OFratio} O/F (idealized injector)")
    #add_phase_markers(ax, end_time_s, end_label)
    ax.legend()
    fig.tight_layout()
    mass_flow_path = f"pliq_mass_flow_{OFratio}{r}.png"
    fig.savefig(mass_flow_path, dpi=180)
    plt.close(fig)
    with open("mdot_curve.eng", "w") as f:
        for t, mdot in zip(df["time_s"], df["total_dyer_mdot_kg_s"]):
            print(f"{t} {mdot:.3f}", file=f)

    # 2) Pressure plot: both tanks + chamber blowdown.
    fig, ax = plt.subplots()
    ax.plot(df["time_s"], df["fuel_tank_pressure_psia"], label="Ethane tank")
    ax.plot(df["time_s"], df["ox_tank_pressure_psia"], label="N2O tank")
    ax.plot(df["time_s"], df["chamber_pressure_psia"], label="Chamber")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Pressure [psia]")
    ax.set_title(f"Pressure at {OFratio} O/F")
    #add_phase_markers(ax, end_time_s, end_label)
    ax.legend()
    fig.tight_layout()
    pressure_path = f"pliq_pressure_{OFratio}{r}.png"
    fig.savefig(pressure_path, dpi=180)
    plt.close(fig)

    # 3) Thrust plot: Dyer, SPI, and HEM comparison curves.
    fig, ax = plt.subplots()
    ax.plot(df["time_s"], df["thrust_dyer_lbf"], label="Dyer")
    ax.plot(df["time_s"], df["thrust_spi_lbf"], label="SPI")
    ax.plot(df["time_s"], df["thrust_hem_lbf"], label="HEM")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Estimated thrust [lbf]")
    ax.set_title(f"Thrust at {OFratio} O/F (idealized injector)")
    #add_phase_markers(ax, end_time_s, end_label)
    ax.legend()
    fig.tight_layout()
    thrust_path = f"pliq_thrust_{OFratio}{r}.png"
    fig.savefig(thrust_path, dpi=180)
    plt.close(fig)
    with open("thrust_curve.eng", "w") as f:
        for t, thrust in zip(df["time_s"], df["thrust_dyer_lbf"]):
            print(f"{t} {thrust:.3f}", file=f)
    total_impulse = 0
    for thrust in df["thrust_dyer_n"]:
        total_impulse += thrust * .01


    print(f"\nWrote {len(df)} full-curve rows to {csv_path}")
    print("Startup:                    instantaneous at t = 0")
    print("Initial steady-state point: calculated at t = 0")
    final_lookup_cstar = float(
        df_with_tailoff["dyer_estimated_cstar_m_s"].dropna().iloc[-1]
    )
    tau_ms = 1000.0 * chamber_blowdown_time_constant_s(
        SIM, final_lookup_cstar
    )
    print(f"Feed transient + tail-off: immediately after t = 0 to {end_time_s:.6f} s")
    vapor_rows = df_with_tailoff[
        df_with_tailoff["phase"] == "tank/feed vapor blowdown"
    ]
    if not vapor_rows.empty:
        vapor_start = float(vapor_rows["time_s"].iloc[0])
        vapor_end = float(vapor_rows["time_s"].iloc[-1])
        print(f"Tank/feed vapor blowdown:  {vapor_start:.6f} to {vapor_end:.6f} s")
    print(f"Chamber blowdown tau:      {tau_ms:.3f} ms")
    print(f"Blowdown complete:         t = {end_time_s:.6f} s")
    print(f"Total impulse: {total_impulse : .3f} N*s")
    print("Saved plots:")
    print(mass_flow_path)
    print(pressure_path)
    print(thrust_path)

if __name__ == "__main__":
    main()
