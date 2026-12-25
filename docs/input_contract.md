# Input contract

What the dispatch engine checks before it builds the model, and what valid inputs look like.
For where the data comes from, see [data_sources.md](data_sources.md).

| Input | Checked by | Rules live in |
|---|---|---|
| `config.yaml` | Pydantic | `src/nem_forecast/dispatch/config.py` |
| Bid profiles, unit register, demand | Pandera | `src/nem_forecast/dispatch/schemas.py` |
| Rules that need more than one table | Plain Python | `src/nem_forecast/dispatch/prep/validate.py` |

The code is the source of truth. **If you change a rule there, update this page.**

- **Error:** the run stops before the model is built.
- **Warning:** a message is logged and the run continues.

The config is checked first, and a bad config stops the run straight away. The tables are then checked
together, so one run normally lists every table problem. The exception is a missing demand column, which
is reported on its own.

## 1. Config (`config.yaml`)

Every failure here is an error. Unknown settings are rejected, which catches typos.

| Setting | Meaning | Allowed | Default |
|---|---|---|---|
| `run.start` | End of the first half-hour, NEM time | On a half-hour, no timezone | Required |
| `run.end` | End of the last half-hour (included) | As above, and not before `start` | Required |
| `run.regions` | Regions to solve | One or more of `QLD1`, `NSW1`, `VIC1`, `SA1`, `TAS1`; no repeats | Required |
| `run.run_id` | Name of the results folder | Text, or `null` for timestamp and config hash | `null` |
| `paths.bid_profiles` | Bid profile CSV | File must exist | Required |
| `paths.unit_register` | Unit register CSV | File must exist | Required |
| `paths.demand` | Demand CSV | File must exist | Required |
| `paths.solver_config` | Solver settings | File must exist | `config/base/solver.yaml` |
| `paths.results_dir` | Where results are written | Any path | `results` |
| `demand.column` | Demand file column to use | Text; must be a column in the file | `COAL_MW` |
| `parameters.V` | Market price cap, $/MWh | Above 0 | Required |
| `parameters.floor` | Market price floor, $/MWh | Below 0 | Required |
| `parameters.delta` | Interval length, hours | 0.5 only | `0.5` |
| `parameters.include_delta_in_objective` | Scale the objective by `delta` | true / false | `false` |
| `parameters.use_mlf` | Divide bid prices by loss factors | true / false | `true` |
| `bands.availability_mode` | Volume offered: `full` scales bids to registered capacity, `historical` uses bid volumes | `full`, `historical` | `full` |
| `bands.never_offered_rule` | Units that offer no volume: `zero` warns, `error` stops the run | `zero`, `error` | `zero` |
| `outputs.write_band_dispatch` | Also write `dispatch_band.csv` | true / false | `false` |
| `highs_options` | Options passed to the solver | Any; not checked | None |

`SA1` and `TAS1` are valid names, but a run needs bid profiles for every region it includes.

## 2. Bid profiles

One row per unit. Only units in the run's regions are checked, except where marked "whole file".
Extra columns are allowed.

| Column | Rule | If broken |
|---|---|---|
| `DUID` | Present, not blank, one row per unit | Error |
| `REGION` | A known region name (whole file) | Error |
| `MAXCAPACITY` | Number above 0, MW | Error |
| `PRICEBAND1`-`PRICEBAND10` | Number from `floor` to `V`, $/MWh | Error |
| `PRICEBAND1`-`PRICEBAND10` | Prices don't decrease from band 1 to 10 (equal is allowed) | Error |
| `BANDAVAIL1`-`BANDAVAIL10` | Number, 0 or more, MW | Error |
| Any other band number, e.g. `PRICEBAND11` | Not allowed (whole file) | Error |

## 3. Unit register

One row per unit and effective date. Only units in the bid profiles for the run's regions are checked.
Extra columns are allowed.

| Column | Rule | If broken |
|---|---|---|
| `DUID` | Present, not blank | Error |
| `REGION` | Present, not blank | Error |
| `MAXCAPACITY` | Number above 0, MW | Error |
| `MLF` (marginal loss factor) | Number above 0, up to 1.5 | Error |
| `MLF` (marginal loss factor) | 0.5 or more | Warning |
| `DUDETAIL_EFFECTIVEDATE` | Valid date, written `YYYY/MM/DD` | Error |
| `DUID` + `DUDETAIL_EFFECTIVEDATE` | No duplicates | Error |

The `MLF` value rules apply only when `use_mlf` is true. The column must always be present.
AEMO's tables call this column `TLF` (transmission loss factor). The file may use either header: `TLF` is
renamed to `MLF` on loading, and error messages say `MLF`.

## 4. Demand

5-minute values, labelled by interval end in NEM time. Only the run's regions and dates are checked.

| Column | Rule | If broken |
|---|---|---|
| `SETTLEMENTDATE` | Valid timestamp on a 5-minute mark | Error |
| `REGIONID` | Column present | Error |
| Column named in `demand.column` | Number, 0 or more, MW | Error |
| `REGIONID` + `SETTLEMENTDATE` | No duplicates | Error |

Demand can't be negative only because it is currently coal generation (`COAL_MW`). Once real net demand
is used, negative values can be valid and this should become a warning.

## 5. Across tables

| Rule | If broken |
|---|---|
| Every region in the run has at least one unit with a bid profile | Error |
| Every unit with a bid profile is in the unit register | Error |
| A unit's region is the same in both files | Error |
| Demand covers every half-hour of the run, with six 5-minute values in each | Error |
| Total bid volume and profile capacity are within 1% of registered capacity | Warning |
| A unit's register entry doesn't change during the run (the entry at the start is used) | Warning |
| Every unit offers some volume | Warning, or error if `never_offered_rule` is `error` |

## Not checked yet

- Every unit has a register entry in effect at the run start. The run still stops, but with an unclear error.
- Demand above total registered capacity, which would cause unserved energy.
- Demand below the volume bid at the price floor, which pushes prices to or near the floor.

A value that is wrong but plausible will pass: these checks only catch the rules listed here.
