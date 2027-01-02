"""The sample datasets: their CSVs (tiny, embedded inline), the list seeded
from them, and bringing an earlier copy of one up to date."""

from __future__ import annotations

import logging

from backend import fitting, storage

# The samples' one logger, under the name it has always had.
logger = logging.getLogger("backend.services.samples")


# ---------------------------------------------------------------------------
# Sample content. CSVs are tiny, embedded inline; ids are fixed & stable.
# ---------------------------------------------------------------------------

# Complete (uncensored) bench-test failure times — the textbook Weibull case.
_BEARINGS_CSV = (
    "hours\n"
    "312\n420\n506\n588\n655\n719\n773\n824\n889\n946\n998\n1051\n"
    "1104\n1158\n1203\n1259\n1312\n1366\n1421\n1485\n1542\n1607\n"
    "1683\n1764\n1842\n1925\n2014\n2118\n2233\n2401\n"
).encode()

# Field returns with right-censoring: units still running carry censored=1.
_PUMP_CSV = (
    "months,censored\n"
    "4,0\n7,0\n9,0\n11,0\n13,0\n15,0\n16,0\n18,0\n19,0\n21,0\n"
    "23,0\n24,0\n26,0\n28,0\n31,0\n34,0\n38,0\n43,0\n"
    "36,1\n36,1\n36,1\n36,1\n36,1\n36,1\n36,1\n"
).encode()

# Long-format degradation histories: 6 brake pads measured every 550 hours.
# Near-linear wear toward the 8 mm replacement threshold.
_BRAKE_WEAR_CSV = (
    "item,hours,wear_mm\n"
    "pad-01,500,1.16\npad-01,1050,1.96\npad-01,1600,2.53\npad-01,2150,3.37\n"
    "pad-01,2700,4.28\npad-01,3250,5.04\npad-01,3800,5.85\npad-01,4350,6.58\n"
    "pad-02,500,1.16\npad-02,1050,1.88\npad-02,1600,2.46\npad-02,2150,3.00\n"
    "pad-02,2700,3.73\npad-02,3250,4.26\npad-02,3800,5.05\npad-02,4350,5.61\n"
    "pad-03,500,1.15\npad-03,1050,1.83\npad-03,1600,2.60\npad-03,2150,3.39\n"
    "pad-03,2700,4.25\npad-03,3250,5.02\npad-03,3800,5.81\npad-03,4350,6.60\n"
    "pad-04,500,1.26\npad-04,1050,2.01\npad-04,1600,2.91\npad-04,2150,3.73\n"
    "pad-04,2700,4.42\npad-04,3250,5.14\npad-04,3800,5.92\npad-04,4350,6.82\n"
    "pad-05,500,1.04\npad-05,1050,1.84\npad-05,1600,2.41\npad-05,2150,3.14\n"
    "pad-05,2700,3.80\npad-05,3250,4.47\npad-05,3800,5.19\npad-05,4350,5.80\n"
    "pad-06,500,0.75\npad-06,1050,1.35\npad-06,1600,1.75\npad-06,2150,2.41\n"
    "pad-06,2700,2.97\npad-06,3250,3.53\npad-06,3800,4.13\npad-06,4350,4.85\n"
).encode()

# Accelerated life test with covariates: valve seals run at combinations of
# temperature and mechanical load. Life falls as either stress rises — the
# textbook proportional-hazards regression case. A crossed 3×2 stress design
# (so temperature and load aren't collinear) with a couple of right-censored
# units still running at the end of the test.
_SEAL_ALT_CSV = (
    "hours,censored,temp_C,load\n"
    "1350,0,60,0.5\n1780,0,60,0.5\n2050,0,60,0.5\n2420,0,60,0.5\n1620,0,60,0.5\n2200,1,60,0.5\n"
    "950,0,60,0.9\n1360,0,60,0.9\n1180,0,60,0.9\n1560,0,60,0.9\n1080,0,60,0.9\n"
    "900,0,80,0.5\n1320,0,80,0.5\n1090,0,80,0.5\n1500,0,80,0.5\n1180,0,80,0.5\n"
    "620,0,80,0.9\n910,0,80,0.9\n760,0,80,0.9\n1080,0,80,0.9\n820,0,80,0.9\n1000,1,80,0.9\n"
    "540,0,100,0.5\n780,0,100,0.5\n650,0,100,0.5\n920,0,100,0.5\n700,0,100,0.5\n"
    "320,0,100,0.9\n510,0,100,0.9\n380,0,100,0.9\n610,0,100,0.9\n450,0,100,0.9\n"
).encode()

# Covariates that change over time (#60): 30 process pumps whose duty is
# switched between 60, 75 and 90% load as the plant's demand changes. One row
# per stretch at one load (start-stop rows): censored is 0 on the stretch
# that ended in a bearing failure, 1 otherwise; pumps still running at the
# 8,000-hour review end on a 1. Simulated from a Weibull proportional-hazards
# model (shape 1.8; each +10% load multiplies the hazard by about 1.6), so a
# Weibull PH fit recovers it.
_PUMP_LOAD_CSV = (
    "pump,start_h,stop_h,censored,load_pct\n"
    "P-01,0,1500,1,90\nP-01,1500,3700,1,75\nP-01,3700,4289,0,90\nP-02,0,1672,0,90\nP-03,0,2300,1,60\n"
    "P-03,2300,3100,1,90\nP-03,3100,3900,1,60\nP-03,3900,5266,0,90\nP-04,0,1700,1,60\nP-04,1700,3800,1,75\n"
    "P-04,3800,4600,1,60\nP-04,4600,5600,1,90\nP-04,5600,7700,1,60\nP-04,7700,8000,1,75\nP-05,0,1100,1,60\n"
    "P-05,1100,2100,1,75\nP-05,2100,3900,1,60\nP-05,3900,5800,1,90\nP-05,5800,6096,0,60\nP-06,0,1795,0,75\n"
    "P-07,0,1900,1,90\nP-07,1900,3400,1,75\nP-07,3400,5800,1,60\nP-07,5800,8000,1,75\nP-08,0,1200,1,90\n"
    "P-08,1200,2800,1,75\nP-08,2800,4298,0,90\nP-09,0,900,1,90\nP-09,900,2100,1,75\nP-09,2100,2900,1,60\n"
    "P-09,2900,3900,1,75\nP-09,3900,5400,1,90\nP-09,5400,7258,0,75\nP-10,0,1300,1,90\nP-10,1300,3800,1,60\n"
    "P-10,3800,6000,1,75\nP-10,6000,6828,0,60\nP-11,0,1400,1,90\nP-11,1400,2700,1,60\nP-11,2700,4200,1,90\n"
    "P-11,4200,6300,1,75\nP-11,6300,8000,1,60\nP-12,0,2100,1,60\nP-12,2100,3000,1,75\nP-12,3000,5100,1,60\n"
    "P-12,5100,5273,0,90\nP-13,0,2300,1,90\nP-13,2300,3660,0,75\nP-14,0,1900,1,75\nP-14,1900,2262,0,90\n"
    "P-15,0,1200,1,60\nP-15,1200,3200,1,90\nP-15,3200,5800,1,75\nP-15,5800,6897,0,90\nP-16,0,1200,1,60\n"
    "P-16,1200,1434,0,90\nP-17,0,1700,1,75\nP-17,1700,2800,1,60\nP-17,2800,3692,0,90\nP-18,0,1700,1,60\n"
    "P-18,1700,3800,1,75\nP-18,3800,4600,1,90\nP-18,4600,6400,1,75\nP-18,6400,6692,0,90\nP-19,0,2400,1,60\n"
    "P-19,2400,4900,1,75\nP-19,4900,5900,1,60\nP-19,5900,8000,1,90\nP-20,0,1400,1,75\nP-20,1400,2136,0,60\n"
    "P-21,0,800,1,90\nP-21,800,3400,1,75\nP-21,3400,5000,1,90\nP-21,5000,6400,1,60\nP-21,6400,7900,1,75\n"
    "P-21,7900,8000,1,60\nP-22,0,1900,1,90\nP-22,1900,1963,0,60\nP-23,0,2400,1,75\nP-23,2400,2574,0,90\n"
    "P-24,0,1500,1,75\nP-24,1500,2800,1,90\nP-24,2800,3900,1,75\nP-24,3900,4063,0,90\nP-25,0,1800,1,60\n"
    "P-25,1800,3227,0,90\nP-26,0,1329,0,90\nP-27,0,1600,1,60\nP-27,1600,2133,0,75\nP-28,0,1700,1,75\n"
    "P-28,1700,2695,0,60\nP-29,0,2000,1,60\nP-29,2000,2517,0,90\nP-30,0,2000,1,60\nP-30,2000,3800,1,75\n"
    "P-30,3800,4288,0,90\n"
).encode()

# Long-format recurrent-event history: 4 compressors, each run to a 5000-hour
# test, with repair (failure) times. Gaps between failures SHRINK over each
# system's life — a deteriorating repairable fleet (Crow-AMSAA β ≈ 2), the
# textbook reliability-growth / repairable-systems demo.
#
# Each repair carries its failure mode (#265), so the reliability growth
# projection runs on the sample as it is: discharge valves fail most (15 of
# 30, from the start — the dominant mode, and the one a redesign would fix),
# then shaft seals (5), bearings (6, wear-out: none before 3,400 h) and
# electrical faults (4). The sample's default projection treats the valve
# and seal as BD modes (fixed after the test, FEF 0.7 and 0.8) and the rest as
# A modes, taking the demonstrated MTBF of ~667 h to a projected ~1,250 h.
_COMPRESSOR_EVENTS_CSV = (
    "compressor,hours,test_end,failure_mode\n"
    "CMP-1,1150,5000,valve\nCMP-1,2050,5000,seal\nCMP-1,2800,5000,valve\nCMP-1,3400,5000,bearing\n"
    "CMP-1,3900,5000,valve\nCMP-1,4350,5000,electrical\nCMP-1,4700,5000,valve\nCMP-1,4980,5000,bearing\n"
    "CMP-2,1400,5000,seal\nCMP-2,2350,5000,valve\nCMP-2,3100,5000,electrical\nCMP-2,3650,5000,valve\n"
    "CMP-2,4150,5000,bearing\nCMP-2,4550,5000,valve\nCMP-2,4900,5000,seal\n"
    "CMP-3,980,5000,valve\nCMP-3,1850,5000,electrical\nCMP-3,2600,5000,seal\nCMP-3,3250,5000,valve\n"
    "CMP-3,3800,5000,valve\nCMP-3,4250,5000,bearing\nCMP-3,4650,5000,valve\nCMP-3,4950,5000,valve\n"
    "CMP-4,1250,5000,electrical\nCMP-4,2200,5000,valve\nCMP-4,2950,5000,seal\nCMP-4,3550,5000,bearing\n"
    "CMP-4,4050,5000,valve\nCMP-4,4500,5000,valve\nCMP-4,4850,5000,bearing\n"
).encode()

# Long-format repair history of ten slurry pumps at two sites (#65), for
# intensity regression and failures by cause: each repair's time, the pump's
# site and duty (% of rated load, fixed per pump), the repair's cause, and
# each pump's end of observation (observed_to). Simulated from a Crow-AMSAA
# power law (β = 1.5) whose rate is about 2.2× as high inland as on the coast
# and rises about 3% per point of duty, so the proportional-intensity fit
# separates the two; seals fail most, then bearings and impellers.
_PUMP_REPAIRS_CSV = (
    "pump,hours,site,duty_pct,cause,observed_to\n"
    "P-01,3470,Coastal,60,impeller,8760\nP-01,5410,Coastal,60,impeller,8760\n"
    "P-01,7150,Coastal,60,impeller,8760\nP-01,8030,Coastal,60,seal,8760\n"
    "P-02,3000,Coastal,70,bearing,8000\nP-02,7380,Coastal,70,bearing,8000\n"
    "P-03,1350,Coastal,80,bearing,8760\nP-03,2730,Coastal,80,seal,8760\nP-03,2960,Coastal,80,seal,8760\n"
    "P-03,4080,Coastal,80,bearing,8760\nP-03,4100,Coastal,80,impeller,8760\n"
    "P-03,4120,Coastal,80,seal,8760\nP-03,5540,Coastal,80,seal,8760\nP-03,7170,Coastal,80,seal,8760\n"
    "P-03,7450,Coastal,80,bearing,8760\nP-03,8180,Coastal,80,seal,8760\n"
    "P-04,400,Coastal,90,impeller,7200\nP-04,1400,Coastal,90,bearing,7200\n"
    "P-04,4900,Coastal,90,bearing,7200\nP-04,6240,Coastal,90,bearing,7200\n"
    "P-04,6630,Coastal,90,seal,7200\nP-04,6640,Coastal,90,impeller,7200\nP-04,7030,Coastal,90,seal,7200\n"
    "P-05,780,Coastal,75,impeller,8760\nP-05,2980,Coastal,75,impeller,8760\n"
    "P-05,6150,Coastal,75,seal,8760\nP-05,7960,Coastal,75,seal,8760\n"
    "P-06,670,Inland,65,bearing,8760\nP-06,3010,Inland,65,bearing,8760\nP-06,3090,Inland,65,seal,8760\n"
    "P-06,5840,Inland,65,impeller,8760\nP-06,6000,Inland,65,impeller,8760\n"
    "P-06,6480,Inland,65,seal,8760\nP-06,6510,Inland,65,impeller,8760\nP-06,6720,Inland,65,seal,8760\n"
    "P-06,6740,Inland,65,seal,8760\nP-06,7030,Inland,65,seal,8760\nP-06,7810,Inland,65,seal,8760\n"
    "P-06,8540,Inland,65,seal,8760\nP-06,8620,Inland,65,seal,8760\n"
    "P-07,1720,Inland,75,bearing,8400\nP-07,5730,Inland,75,bearing,8400\nP-07,5740,Inland,75,seal,8400\n"
    "P-07,5950,Inland,75,bearing,8400\nP-07,6250,Inland,75,impeller,8400\n"
    "P-07,7920,Inland,75,impeller,8400\nP-07,8310,Inland,75,bearing,8400\nP-07,8380,Inland,75,seal,8400\n"
    "P-08,2000,Inland,85,seal,8760\nP-08,2270,Inland,85,seal,8760\nP-08,2450,Inland,85,seal,8760\n"
    "P-08,2710,Inland,85,bearing,8760\nP-08,2990,Inland,85,impeller,8760\nP-08,3680,Inland,85,seal,8760\n"
    "P-08,4840,Inland,85,impeller,8760\nP-08,5280,Inland,85,bearing,8760\nP-08,5350,Inland,85,seal,8760\n"
    "P-08,5650,Inland,85,seal,8760\nP-08,5940,Inland,85,bearing,8760\nP-08,5980,Inland,85,seal,8760\n"
    "P-08,6050,Inland,85,seal,8760\nP-08,6310,Inland,85,seal,8760\nP-08,6410,Inland,85,impeller,8760\n"
    "P-08,7760,Inland,85,impeller,8760\nP-08,7910,Inland,85,impeller,8760\n"
    "P-08,7980,Inland,85,bearing,8760\nP-08,8520,Inland,85,seal,8760\n"
    "P-09,550,Inland,95,seal,6800\nP-09,950,Inland,95,seal,6800\nP-09,1170,Inland,95,seal,6800\n"
    "P-09,1180,Inland,95,seal,6800\nP-09,1870,Inland,95,seal,6800\nP-09,2100,Inland,95,seal,6800\n"
    "P-09,2320,Inland,95,seal,6800\nP-09,3180,Inland,95,bearing,6800\nP-09,3440,Inland,95,seal,6800\n"
    "P-09,3450,Inland,95,seal,6800\nP-09,3840,Inland,95,seal,6800\nP-09,4320,Inland,95,seal,6800\n"
    "P-09,4910,Inland,95,impeller,6800\nP-09,4920,Inland,95,seal,6800\nP-09,6300,Inland,95,seal,6800\n"
    "P-09,6320,Inland,95,seal,6800\nP-09,6590,Inland,95,seal,6800\n"
    "P-10,2470,Inland,80,seal,8760\nP-10,2610,Inland,80,impeller,8760\nP-10,4010,Inland,80,seal,8760\n"
    "P-10,4960,Inland,80,seal,8760\nP-10,5230,Inland,80,impeller,8760\nP-10,5320,Inland,80,seal,8760\n"
    "P-10,7050,Inland,80,impeller,8760\nP-10,7770,Inland,80,bearing,8760\nP-10,7800,Inland,80,seal,8760\n"
    "P-10,8020,Inland,80,seal,8760\nP-10,8510,Inland,80,seal,8760\n"
).encode()

# The sample's default growth-projection settings (#265): valve and seal are
# BD modes (fixed after the test), bearing and electrical A modes; the test
# end comes from the data's test_end column.
_COMPRESSOR_PROJECTION = {"mode_column": "failure_mode", "fef": {"valve": 0.7, "seal": 0.8},
                          "bc": [], "test_end": None}

# Nelson's classic insulating-fluid accelerated life test: time to breakdown of
# an insulating fluid between electrodes held at constant voltage — the textbook
# inverse-power-law ALT dataset (Nelson, *Applied Life Data Analysis*, Wiley
# 1982). Values via the `breakdown` dataset in the R package UsingR, restricted
# to the four well-populated levels (30–36 kV, n = 11/15/19/15); the 34 kV level
# is restored to the full precision of the published listing because UsingR
# truncates times of 8 minutes and over.
_INSULATING_FLUID_CSV = (
    "minutes,kV\n7.7,30\n17,30\n20,30\n21,30\n22,30\n43,30\n47,30\n139,30\n"
    "144,30\n175,30\n194,30\n0.27,32\n0.4,32\n0.69,32\n0.79,32\n2.75,32\n"
    "3.9,32\n9.8,32\n14,32\n16,32\n27,32\n53,32\n82,32\n89,32\n100,32\n"
    "215,32\n0.19,34\n0.78,34\n0.96,34\n1.31,34\n2.78,34\n3.16,34\n4.15,34\n"
    "4.67,34\n4.85,34\n6.5,34\n7.35,34\n8.01,34\n8.27,34\n12.06,34\n"
    "31.75,34\n32.52,34\n33.91,34\n36.71,34\n72.89,34\n0.35,36\n0.59,36\n"
    "0.96,36\n0.99,36\n1.69,36\n1.97,36\n2.07,36\n2.58,36\n2.71,36\n2.9,36\n"
    "3.67,36\n3.99,36\n5.35,36\n13.77,36\n25.5,36\n"
).encode()

# Life data by failure mode (#177): 72 pumps at two sites, each run until it
# failed or the records stopped. A failed pump names its mode; a blank mode
# is a pump still running. Bearing wear is the wear-out mode, faster at a
# higher duty; seal leaks come early and are commoner at site B; impeller
# damage is rare and random. The competing-risks demo: seal leaks lead early,
# bearing wear overtakes them, and Gray's test finds the sites differ in
# seal leaks only.
_PUMP_MODES_CSV = (
    "pump,hours,failure_mode,site,duty_pct\n"
    "P-01,4810,bearing wear,A,90\nP-02,3430,bearing wear,B,90\nP-03,920,impeller damage,A,90\n"
    "P-04,2810,bearing wear,B,90\nP-05,4720,,A,60\nP-06,1930,bearing wear,B,90\n"
    "P-07,3730,bearing wear,A,90\nP-08,1960,seal leak,B,60\nP-09,4180,,A,60\nP-10,4550,,B,60\n"
    "P-11,4180,bearing wear,A,90\nP-12,3050,bearing wear,B,90\nP-13,5240,,A,75\n"
    "P-14,2750,seal leak,B,75\nP-15,5360,bearing wear,A,90\nP-16,3980,,B,60\n"
    "P-17,2790,bearing wear,A,90\nP-18,3870,,B,90\nP-19,5540,,A,60\nP-20,2640,bearing wear,B,90\n"
    "P-21,4850,bearing wear,A,90\nP-22,5290,seal leak,B,60\nP-23,1470,bearing wear,A,75\n"
    "P-24,2360,bearing wear,B,90\nP-25,2600,bearing wear,A,90\nP-26,420,seal leak,B,60\n"
    "P-27,1400,seal leak,A,75\nP-28,4250,bearing wear,B,75\nP-29,4340,bearing wear,A,75\n"
    "P-30,2600,bearing wear,B,90\nP-31,3980,,A,90\nP-32,4820,bearing wear,B,75\n"
    "P-33,2860,bearing wear,A,90\nP-34,4290,seal leak,B,75\nP-35,4170,bearing wear,A,90\n"
    "P-36,340,seal leak,B,60\nP-37,3020,bearing wear,A,90\nP-38,1080,bearing wear,B,90\n"
    "P-39,6600,,A,75\nP-40,3070,seal leak,B,75\nP-41,4020,,A,60\nP-42,4350,,B,60\nP-43,6280,,A,60\n"
    "P-44,410,seal leak,B,90\nP-45,4510,seal leak,A,75\nP-46,2260,impeller damage,B,90\n"
    "P-47,4290,bearing wear,A,75\nP-48,500,seal leak,B,75\nP-49,5410,,A,75\n"
    "P-50,2450,impeller damage,B,90\nP-51,7210,,A,75\nP-52,220,seal leak,B,90\nP-53,6150,,A,75\n"
    "P-54,3920,,B,60\nP-55,3960,bearing wear,A,90\nP-56,3550,seal leak,B,75\nP-57,4520,,A,90\n"
    "P-58,3820,bearing wear,B,90\nP-59,7010,,A,60\nP-60,820,impeller damage,B,60\n"
    "P-61,3770,bearing wear,A,90\nP-62,4280,impeller damage,B,60\nP-63,3520,,A,60\n"
    "P-64,4260,seal leak,B,75\nP-65,5730,bearing wear,A,75\nP-66,2990,bearing wear,B,90\n"
    "P-67,5940,bearing wear,A,90\nP-68,1490,impeller damage,B,75\nP-69,6750,,A,60\nP-70,6960,,B,75\n"
    "P-71,4210,,A,60\nP-72,50,seal leak,B,60\n"
).encode()

def _feed_pump_fleet(n: int = 40, seed: int = 12, stop: float = 120.0, every: float = 10.0) -> tuple[bytes, bytes]:
    """Condition and life in one dataset: ``(life data, measurements)`` for
    40 feed pumps watched for 120 days, their vibration read every 10 days.
    Drawn from a joint model (each pump's vibration follows its own straight
    line; a Weibull failure rate rises with the vibration now and with a
    heavier duty, ``load`` 1), so the condition and life fit recovers it:
    35 pumps fail, 5 are still running with their own readings to judge
    them by. Deterministic (a fixed seed), so the seed is idempotent."""
    import numpy as np

    truth = dict(a=2.0, b=0.02, sd_a=0.3, sd_b=0.004, sd_noise=0.15, alpha=150.0, beta=2.0, zeta=0.8, ref=2.0,
                 load=0.5)
    rng = np.random.default_rng(seed)
    grid = np.linspace(0, 1000, 20001)
    life = ["pump,age_days,running,load"]
    reads = ["pump,age_days,vibration_mm_s"]
    for k in range(n):
        load = k % 2
        a, b = rng.normal(truth["a"], truth["sd_a"]), rng.normal(truth["b"], truth["sd_b"])
        h = (truth["beta"] / truth["alpha"] * (np.maximum(grid, 1e-12) / truth["alpha"]) ** (truth["beta"] - 1)
             * np.exp(truth["zeta"] * (a + b * grid - truth["ref"]) + truth["load"] * load))
        cum = np.concatenate([[0], np.cumsum((h[1:] + h[:-1]) / 2 * np.diff(grid))])
        t_fail = float(np.interp(rng.exponential(), cum, grid))
        end = min(t_fail, stop)
        ages = np.arange(0.0, end, every)
        y = a + b * ages + rng.normal(0, truth["sd_noise"], ages.size)
        uid = f"P-{k + 1:02d}"
        life.append(f"{uid},{end:.1f},{int(t_fail >= stop)},{load}")
        reads += [f"{uid},{t:g},{v:.3f}" for t, v in zip(ages, y)]
    return ("\n".join(life) + "\n").encode(), ("\n".join(reads) + "\n").encode()


_FEED_PUMP_LIVES_CSV, _FEED_PUMP_VIBRATION_CSV = _feed_pump_fleet()

SAMPLE_DATASETS = [
    {
        "id": "sample-ds-bearings",
        "name": "Bearing fatigue test",
        "csv": _BEARINGS_CSV,
    },
    {
        # One dataset with both parts (docs/datasets.md): the pumps' lives
        # and their vibration readings, for condition and life.
        "id": "sample-ds-feed-pumps",
        "name": "Feed pumps — lives and vibration readings",
        "csv": _FEED_PUMP_LIVES_CSV,
        "measurements": _FEED_PUMP_VIBRATION_CSV,
    },
    {
        "id": "sample-ds-insulating-fluid",
        "name": "Insulating fluid breakdown vs. voltage",
        "csv": _INSULATING_FLUID_CSV,
    },
    {
        "id": "sample-ds-compressor-events",
        "name": "Compressor fleet — repair history",
        "csv": _COMPRESSOR_EVENTS_CSV,
    },
    {
        "id": "sample-ds-pump-repairs",
        "name": "Slurry pumps — repairs by site and duty",
        "csv": _PUMP_REPAIRS_CSV,
    },
    {
        "id": "sample-ds-seal-alt",
        "name": "Valve seal life vs. temperature & load",
        "csv": _SEAL_ALT_CSV,
    },
    {
        "id": "sample-ds-pumps",
        "name": "Pump field returns",
        "csv": _PUMP_CSV,
    },
    {
        "id": "sample-ds-brake-wear",
        "name": "Brake pad wear",
        "csv": _BRAKE_WEAR_CSV,
    },
    {
        "id": "sample-ds-pump-load",
        "name": "Pump bearings under changing load",
        "csv": _PUMP_LOAD_CSV,
    },
    {
        "id": "sample-ds-pump-modes",
        "name": "Pump failures by mode",
        "csv": _PUMP_MODES_CSV,
    },
]


def _upgrade_sample_dataset(db, spec: dict, existing: dict) -> None:
    """Bring an already-seeded shared sample dataset up to date when this
    release's copy ADDS columns to it (#265: the compressor history's
    failure_mode). Samples are seeded once and shared by every user, so a
    changed CSV in code otherwise never reaches a running deployment. Only
    added columns trigger it — rows and existing columns are the same data —
    so models fitted to the sample stay valid."""
    have = {str(c.get("name")) for c in existing.get("columns") or [] if isinstance(c, dict)}
    df = fitting.read_dataframe(spec["csv"])
    update: dict = {}
    if set(map(str, df.columns)) - have:
        update.update({
            "data": spec["csv"],
            "checksum": storage.checksum(spec["csv"]),
            "n_rows": int(df.shape[0]),
            "columns": [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        })
    # A measurements part this release gives the sample (never one it has).
    if spec.get("measurements") and not existing.get("measurements"):
        update["measurements"] = _sample_part(spec["measurements"]).model_dump()
    if not update:
        return
    db.datasets.update_one({"_id": spec["id"]}, {"$set": update})
    logger.info("Upgraded sample dataset %r (%s).", spec["id"],
                "new columns" if "data" in update else "measurements")


def _sample_part(csv: bytes):
    """A sample dataset's measurements part from its CSV."""
    from backend.schema import DatasetPart

    df = fitting.read_dataframe(csv)
    return DatasetPart(checksum=storage.checksum(csv), n_rows=int(df.shape[0]),
                       columns=[{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns], data=csv)
