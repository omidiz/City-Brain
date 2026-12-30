# How the model works

This page states what the simulation does, what it assumes, and how it is checked. The city is
invented, so every number it produces describes the model, not a real place.

## The city

`synthetic_city` in `city/network.py` builds a 6 × 6 km street grid with a few streets removed, split by a
river with three bridges. Jobs concentrate west of the river; roughly half the residents who
commute from the east have to cross it. There is one metro line and five bus lines.

`City` is a plain set of arrays. Anything that can fill it, such as an OpenStreetMap importer,
can use the rest of the code unchanged.

## The people

20,000 agents stand for 100,000 residents, so street and vehicle capacities are scaled by 1/5.
Agents belong to households with an income group, cars and children. Everyone has a day plan made
of tours that start and end at home.

Children aged 6 to 11 are taken to school by an adult. This is what connects school hours to car
traffic: a parent who drives to school often drives on to work.

## One day (`simulation/engine.py`)

- **Cars** follow a spatial queue model. A car spends at least the free-flow time on a street,
  leaves in first-in-first-out order no faster than capacity allows, and can enter the next street
  only if there is room. Queues therefore spill back. A car blocked for 60 s squeezes in, which
  prevents artificial gridlock.
- **Transit** vehicles have limited room. People who do not fit wait for the next one. Buses use
  the street travel times learned so far, so they are slowed by traffic.
- **Walking** has a fixed speed of 1.25 m/s.

## Learning (`simulation/learning.py`)

After each day, travel times (5-minute bins, interpolated) and waiting times (hourly) are blended
into what people know. A random share of people then switch to their cheapest option: mode, route
and departure time. The share falls from 50% to 3%.

Convergence is reported as the relative gap: how much people could still save by switching,
divided by what they spend now. The baseline settles near 1%; a bridge closure near 2%.

## Preferences (`simulation/choice.py`)

Costs are measured in minutes of in-vehicle time. Walking and waiting count double, each boarding
adds 4 minutes, and money is converted with an income-dependent value of time. Taste differences
are drawn once and then frozen. Picking the cheapest option is then equivalent to a logit model,
and the same person can be compared before and after a change.

Drivers choose the *quickest* route; distance costs affect whether they drive, not which way.

## Comparing scenarios (`analysis/experiments.py`)

Both arms start from the same settled baseline, adapt for 30 days and face the same random draws.
An empty scenario therefore gives exactly zero change, which is tested. Reported values average
the last three days. The study repeats this for five populations and reports 95% confidence
intervals. The optimisers' advice is computed on a sixth population that is not part of the
evaluation.

Individual days vary a lot. In a placebo run, where nothing changes but the random draws, about 13%
of people look better off and 13% worse off, while the average moves by 0.07 minutes
(95% interval −0.03 to 0.17; `results/placebo.json`).
City Brain therefore reports averages by group and by home location, never counts of individual
winners. A home location counts as changed when its mean is more than 2.5 standard errors from
zero; in the placebo run about 1% of locations pass.

The intervals cover who lives in the city. They do not cover uncertainty in the parameters.

## Optimisation

- **Service centres:** a p-median problem solved as a mixed-integer program. The demand is the
  residents who visit a centre; the cost is door-to-door time in the simulated city.
- **Bus frequencies:** one headway per line, chosen with CP-SAT to minimise waiting (including
  being left behind) without using more buses than today.

Both assume that behaviour stays as it is, so their three best answers are simulated and judged
by the simulation.

## What is checked

| Check | Test |
|---|---|
| Queueing delay at a bottleneck equals the analytic value within 1% | `test_bottleneck_delay_matches_deterministic_queueing` |
| Two competing routes end up equally fast (Wardrop) | `test_two_routes_reach_equal_travel_times` |
| Cars are neither lost nor duplicated on any street | `test_cars_are_conserved_on_every_link` |
| Full trains leave the right number of people behind | `test_full_vehicles_leave_people_behind` |
| Shortest paths agree with NetworkX | `test_drive_tree_matches_networkx` |
| Doing nothing changes nothing | `test_doing_nothing_changes_nothing` |
| A placebo run shows no effect | `test_placebo_shows_no_effect` |
| A closed street carries no cars | `test_closed_bridge_carries_no_cars_and_hurts` |
| Optimisers agree with brute force on small cases | `test_p_median_…`, `test_fleet_allocation_…` |

## Known limits

- No trips are added, cancelled or moved to another destination, except visits to a new, closer
  service centre. Induced demand is therefore missing.
- Homes and jobs do not move. Land values do not react.
- Traffic lights are averaged into junction delays. Buses do not take up road space.
- Passengers wait for one planned line even when another would also do.
- Trips that would need more than three vehicles are not offered by transit.
- Parameters are plausible assumptions, not estimates. Construction and operating costs are left out.
