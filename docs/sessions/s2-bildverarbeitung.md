# Session S2: Bildverarbeitung

Branch: `s2-bildverarbeitung`. Module: `klex/vision`. Config groups: `camera`, `vision`. Read `_gemeinsam.md` first.

## Build (F10 to F14, T04)

1. **Fixed capture settings (F10).** The settings (exposure, gain, white balance gains, focus) are data in config and are what the camera interface is called with. Nothing automatic. The real picamera2 code is S6's; you define and document exactly which values S6 has to apply.
2. **Reference card calibration (F11).** From one frame of the reference card: locate the patches (the card sits at a fixed place in the photo box, so configured patch positions plus a robust mean of the inner pixels of each patch is enough; do not build general card detection), take the mean camera value per patch, and fit by least squares a correction from camera values to CIELAB against the card's known values. Decide and justify the form of the correction (for example a matrix on linear RGB to XYZ, then to CIELAB, possibly with a few polynomial terms) by its residual on held-out patches. Report the residual Delta E per patch. Result is plain data that the database stores with a date (F53), and it is repeatable.
3. **Dominant colours (F12).** Convert the object pixels to CIELAB with the calibration, separate the object from the photo box background (the placeholder returns the floor as the largest colour; fix that), cluster in CIELAB, return three to five colours with their share, stable in order between repeated captures of the same object. Merge clusters that are closer than a small Delta E.
4. **Repeatability (F14, T04).** A function or script that captures the same reference patches several times and reports the spread and the deviation from the known values, in the form the test protocol needs.

## Done when

The general done rules hold, and in the simulator: calibration on the simulated card brings the residual to a small Delta E on patches not used for the fit, a synthetic object with known flat colours comes back with those colours within a few Delta E and without the background, and the T04 script reports spread under the limit.
