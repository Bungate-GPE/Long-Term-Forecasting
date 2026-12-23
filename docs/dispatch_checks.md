# Dispatch solution checks

After every dispatch solve, the checker tests whether the solution is correct **for the inputs the model was
given**. It does not test whether those inputs are right.

The code is in `src/nem_forecast/dispatch/checks.py`. It uses only the model's inputs and results, not the model's
own equations, so a mistake in the formulation cannot hide itself.

## Terms

- **Band:** one of up to 10 price and volume steps a unit offers in each interval.
- **Offer:** the band's price in $/MWh, after dividing by the unit's loss factor (if enabled) and applying the
  price floor.
- **Unserved:** demand that was not met, in MW.
- **Surplus:** generation above demand, in MW.

## The checks

All nine checks currently have severity `error`.

### Physical checks

| Check | What must be true | Tested for |
|---|---|---|
| `values_finite` | Every dispatch, price, unserved and surplus value is a real number, not missing or infinite | Every value |
| `energy_balance` | Dispatch + unserved - surplus = net demand | Each region and interval |
| `band_limits` | Dispatch is between zero and the volume offered | Each band and interval |
| `slack_non_negative` | Unserved and surplus are not negative | Each region and interval |

### Order checks

| Check | What must be true | Tested for |
|---|---|---|
| `band_order` | A unit does not use a band while one of its own cheaper bands has spare volume | Each band used |
| `merit_order` | No band is used while a cheaper band from any unit in the same region has spare volume | Each band used |

These compare offers, not band numbers, so bands with equal offers can fill in any order.

**Example:** a unit offers 100 MW at $20 and 100 MW at $50. Using 60 MW of the first band and 70 MW of the second
fails `band_order`, because 40 MW was still available at $20.

### Price checks

| Check | What must be true | Tested for |
|---|---|---|
| `price_part_used_band` | The spot price equals the band's offer | Each part-used band |
| `price_full_band` | The spot price is at or above the band's offer | Each full band |
| `price_unused_band` | The spot price is at or below the band's offer | Each unused band |

When demand falls exactly where one band ends and the next begins, any price between the two offers is valid. These
checks allow for that.

**Example:** if a band offered at $50 is part-used, the spot price in that region must be $50.

## Tolerances

Solver results carry tiny rounding differences, so the checks allow:

- **Volumes:** 0.0001 MW
- **Prices:** $0.0001/MWh

Bands of 0.0002 MW or less are skipped in the price checks, because they are too small to classify as full or unused.

## Reading the report

The report is printed at the end of each run. This one is from the November 2026 case:

```
solution checks: 9 run, 9 passed, 0 failed
  PASS  values_finite          511200 tested
  PASS  energy_balance         4320 tested
  PASS  band_limits            498240 tested
  PASS  slack_non_negative     8640 tested
  PASS  band_order             106077 tested
  PASS  merit_order            106077 tested
  PASS  price_part_used_band   2821 tested
  PASS  price_full_band        103256 tested
  PASS  price_unused_band      392163 tested
```

- **Tested** is the number of items the check looked at. A pass with 0 tested means there was nothing to check.
- **Failures** are listed under the check, with the unit or region, the interval and the values involved. Up to 20 are
  shown per check, followed by a count of the rest.
- **Severity** decides what happens next. A failed `error` stops the run with a `CheckError`, after the outputs have
  been written so they can be inspected. A failed `warning` is only reported.

## What is not checked

- **Inputs:** bids, demand, unit capacities and loss factors are taken as given.
- **Price during unserved energy or surplus:** nothing tests that the price is at the cap or the floor.
- **Total cost:** the solver's objective value is not recalculated.

`merit_order` is valid only while offers alone decide dispatch within a region. Interconnectors, ramp rates or minimum
load can correctly run units out of merit, so this check will need replacing when they are added.

## Adding a check

1. In `checks.py`, write a function that takes `CheckData` and returns an `Outcome`: the number tested and a message for
   each failure.
2. Add a `Check` entry to the `CHECKS` list, with severity `ERROR` (the default) or `WARNING`.
3. In `tests/invariants/test_dispatch_checks.py`, add a test that breaks a correct solution and confirms the new check
   fails. Update the expected number of checks there too.
4. Add the check to this document.
