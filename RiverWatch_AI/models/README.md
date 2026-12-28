# RiverWatch AI - U-Net Model Directory

Place your trained TensorFlow/Keras semantic segmentation model at:

`models/unet_model.keras`

## Expected Model Contract
- **Input Tensor Shape**: `(None, H, W, C)` — standard `256 x 256 x 3` normalized RGB (or `C`-channel Sentinel-2 composite matching your trained checkpoint). Pixel values normalized to `[0.0, 1.0]`.
- **Output Tensor Shape**: `(None, H, W, 4)` softmax class probabilities:
  - Class `0`: Barren land / Other
  - Class `1`: River / Waterbody
  - Class `2`: Built-up area / Impervious structures
  - Class `3`: Vegetation

## Behavior When Unset
Per strict platform integrity rules, **RiverWatch AI never fabricates predictions**. If `models/unet_model.keras` is missing, the segmentation pipeline explicitly reports `Model Unavailable` and guides administrators/engineers to train or supply valid weights.

## Training Your Model
Use `models/train_unet.py` with labeled Sentinel-2 / optical satellite tiles (`images/` + `masks/` with integer labels `0..3`) to train and export `models/unet_model.keras`.
