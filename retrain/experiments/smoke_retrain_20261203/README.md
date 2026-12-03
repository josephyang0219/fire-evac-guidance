# Smoke retraining artifact, 2026-12-03

This directory adds the smoke fine-tuning result without modifying existing project files.

- `best_reparam_fire7_smoke.pt` is the deployment-form YOLOv7-tiny PyTorch checkpoint.
- `smoke_annotations.zip` contains 12 manually initialized smoke labels and preview images.
- `data_smoke.yaml` records the seven-class order.
- `yolov7-tiny-fire7-deploy.yaml` is the deployment graph.

Class order

0 cabinet, 1 boxes, 2 furniture, 3 rubble, 4 gate, 5 smoke, 6 person.

Training used 20 CPU epochs at 320x320, starting from the previous best checkpoint. Validation gave overall Precision 0.741, Recall 0.510, mAP@0.5 0.667. Smoke gave Precision 1.000, Recall 0.000, mAP@0.5 0.996 on four smoke validation images. The smoke metric is only a sanity check because the validation set is very small and the boxes are broad due to low-contrast smoke.

For Realtek conversion use model type YOLOv7-TINY-Pytorch, input 576x320, UINT8, and 7 classes. The resulting `.nb` still requires the normal header check before deployment.
