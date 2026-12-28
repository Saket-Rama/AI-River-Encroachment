"""TensorFlow/Keras U-Net architecture and training entrypoint for RiverWatch AI.

Classes:
    0: Barren land / Other
    1: River / Waterbody
    2: Built-up area / Impervious structures
    3: Vegetation
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers


NUM_CLASSES = 4
CLASS_NAMES = {
    0: "Barren Land",
    1: "River",
    2: "Built-up Area",
    3: "Vegetation",
}


def conv_block(x: tf.Tensor, filters: int) -> tf.Tensor:
    """Two 3x3 Conv-BatchNorm-ReLU layers for U-Net encoder/decoder stages."""
    x = layers.Conv2D(filters, 3, padding="same", use_bias=False)(x)
    x = layers.BatchNormalization()(x)
    x = layers.ReLU()(x)
    x = layers.Conv2D(filters, 3, padding="same", use_bias=False)(x)
    x = layers.BatchNormalization()(x)
    x = layers.ReLU()(x)
    return x


def build_unet(
    input_shape: tuple[int, int, int] = (256, 256, 3),
    num_classes: int = NUM_CLASSES,
    base_filters: int = 32,
) -> keras.Model:
    """Construct a 4-level U-Net semantic segmentation model in Keras."""
    inputs = keras.Input(shape=input_shape, name="satellite_patch")

    # Encoder
    c1 = conv_block(inputs, base_filters)
    p1 = layers.MaxPooling2D((2, 2))(c1)

    c2 = conv_block(p1, base_filters * 2)
    p2 = layers.MaxPooling2D((2, 2))(c2)

    c3 = conv_block(p2, base_filters * 4)
    p3 = layers.MaxPooling2D((2, 2))(c3)

    c4 = conv_block(p3, base_filters * 8)
    p4 = layers.MaxPooling2D((2, 2))(c4)

    # Bottleneck
    bn = conv_block(p4, base_filters * 16)

    # Decoder
    u4 = layers.UpSampling2D((2, 2))(bn)
    u4 = layers.Concatenate()([u4, c4])
    d4 = conv_block(u4, base_filters * 8)

    u3 = layers.UpSampling2D((2, 2))(d4)
    u3 = layers.Concatenate()([u3, c3])
    d3 = conv_block(u3, base_filters * 4)

    u2 = layers.UpSampling2D((2, 2))(d3)
    u2 = layers.Concatenate()([u2, c2])
    d2 = conv_block(u2, base_filters * 2)

    u1 = layers.UpSampling2D((2, 2))(d2)
    u1 = layers.Concatenate()([u1, c1])
    d1 = conv_block(u1, base_filters)

    outputs = layers.Conv2D(
        num_classes, 1, activation="softmax", name="landcover_probabilities"
    )(d1)

    model = keras.Model(inputs=inputs, outputs=outputs, name="riverwatch_unet")
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )
    return model


def load_patch_dataset(
    images_dir: Path, masks_dir: Path, tile_size: int = 256
) -> tuple[np.ndarray, np.ndarray]:
    """Load matched RGB/PNG/TIF patches and integer masks (0..3)."""
    import cv2

    image_paths = sorted(
        p for p in images_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
    )
    if not image_paths:
        raise FileNotFoundError(f"No training patches found in {images_dir}")

    xs, ys = [], []
    for img_path in image_paths:
        mask_path = masks_dir / f"{img_path.stem}.png"
        if not mask_path.exists():
            continue
        img = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        if img is None or mask is None:
            continue
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (tile_size, tile_size), interpolation=cv2.INTER_LINEAR)
        mask = cv2.resize(mask, (tile_size, tile_size), interpolation=cv2.INTER_NEAREST)
        xs.append(img.astype(np.float32) / 255.0)
        ys.append(np.clip(mask, 0, NUM_CLASSES - 1).astype(np.uint8))

    if not xs:
        raise ValueError("No valid (image, mask) pairs matched by filename stem.")

    return np.stack(xs, axis=0), np.stack(ys, axis=0)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train RiverWatch AI 4-Class U-Net")
    parser.add_argument("--images-dir", type=Path, required=True)
    parser.add_argument("--masks-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "unet_model.keras")
    parser.add_argument("--tile-size", type=int, default=256)
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()

    x, y = load_patch_dataset(args.images_dir, args.masks_dir, tile_size=args.tile_size)
    model = build_unet(input_shape=(args.tile_size, args.tile_size, 3))

    callbacks = [
        keras.callbacks.ModelCheckpoint(
            filepath=str(args.output),
            save_best_only=True,
            monitor="val_loss",
        ),
        keras.callbacks.EarlyStopping(patience=6, restore_best_weights=True),
    ]
    model.fit(
        x,
        y,
        validation_split=0.2,
        epochs=args.epochs,
        batch_size=args.batch_size,
        callbacks=callbacks,
    )
    model.save(args.output)
    print(f"Saved trained model to {args.output}")


if __name__ == "__main__":
    main()
