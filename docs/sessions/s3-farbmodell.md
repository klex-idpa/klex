# Session S3: Farbmodell und Optimierer

Branch: `s3-farbmodell`. Module: `klex/color` (model, optimizer, sensor calibration). Config groups: `mixing`, `model`, `sensor`. Read `_gemeinsam.md` first.

## Build (F20 to F24, F41 maths, F43, F44 "no improvement", T06)

1. **Sensor calibration (F41).** Dark value, white value, reference patches measured at the sensor position, least-squares correction from the sensor channels to CIELAB. Same CIELAB scale as the camera. Report the residual.
2. **Mixing model, primary variant (F20, F24): linear absorption on the spectral channels.** Absorbance per sensor channel as a linear function of what is in the cup, fitted from data points with non-negative least squares, then converted to CIELAB with the sensor calibration. It has to work with few data points (assume 30 to 60 real ones).
3. **Mixing model, second variant (F24, Soll): small neural net** (scikit-learn MLPRegressor) from cup content to the three CIELAB values. Keep it small and regularised.
4. **Train and test split and comparison (F20, T06).** Split data points into training and test, fit both variants, report mean and maximum Delta E on the test part, pick the better one for operation, and write a comparison report (Markdown plus the numbers as data) that goes into the test protocol. A command runs this from the data points in the database.
5. **Recipe optimizer (F21, F22, F23).** `scipy.optimize` (SLSQP or a better fitting method, with multiple starts because the problem is not convex) minimising Delta E 2000 between prediction and target, with no negative amounts and the first-mix volume. The first mix aims at the lightened target (F23).
6. **Correction optimizer (F43, F44).** Given the cup content and the last measurement, find additions (never negative, total volume limit) that minimise the predicted Delta E to the target. Use the gap between prediction and measurement of the current cup to correct the prediction (the model is never exact). Return "no improvement" when no addition within the limits helps by more than the configured minimum.
7. **Every correction round is a new data point** (risk table, chapter 7.3): provide the function that refits the model including the rounds of finished runs. Control (S4) decides when to call it.

## Decisions already taken by the conductor

- **Reachability (F22).** S1 compares the prediction with the lightened target. Change it: "erwartete Abweichung" and `reachable` are judged against the real target, as the best Delta E the model can reach for that target without the lightening. The first mix is still computed for the lightened target. Keep both numbers in `Recipe` and update the interface document. This is an approved change to the `Recipe` semantics.
- **Model input is the cup content in ml, not only the shares.** Reason: seen from above through a transparent liquid onto a white cup floor, the colour may depend on the amount of dye in the light path rather than on the shares, so adding water might not lighten the mix at all. Real data will decide. Add `predict_volumes(volumes_ml)` (and the array form) to the model interface, let the optimizers use it, and build the absorption model so that it can represent both behaviours and the fit decides. `predict(fractions)` stays for compatibility. This is an approved interface change inside your module; document it.
- The simulator will get a switch for the two optical behaviours (shares or light path) from session S1 on branch `s1b-sim-optik`, merged into main soon. Your model and optimizers must reach the target in both modes. Until it is merged, develop against the current behaviour and merge main when the conductor tells you.
- `mixing.min_dose_ml` and `mixing.min_improvement_delta_e` are our own assumptions, not Pflichtenheft values. Keep them configurable and mark them as such.

## Done when

The general done rules hold, and in the simulator: a model fitted on about 50 simulated data points (collected cumulatively, as F51 does) predicts held-out mixes with a small mean Delta E; for reachable targets the first recipe plus corrections bring the simulated cup under Delta E 5 within six rounds in most cases (report the success rate over a spread of targets); an unreachable target is flagged before start; corrections never exceed 100 ml and never contain negative amounts.
