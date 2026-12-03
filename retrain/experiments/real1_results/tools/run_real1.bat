@echo off
cd /d "C:\Users\waipj\fire_retrain7"
set "PY=C:\Users\waipj\AppData\Local\Programs\Python\Python313\python.exe"
set TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
echo start %date% %time% > progress_real1.txt
"%PY%" real\build_real.py > stage_build_real1.txt 2>&1 || (echo build fail >> progress_real1.txt & exit /b 2)
"%PY%" scripts\make_dataset.py --out ds7_real1 --work C:\Users\waipj\fire_retrain7 --src out/dr_s601_v6@train --src out/empty_s602_v6 --src out/dr_s603_v6_val@val --src real/real1_train:3@train --src real/real1_val@val --val 0.2 --colab-path C:/Users/waipj/fire_retrain7/ds7_real1 > stage_dataset_real1.txt 2>&1 || (echo dataset fail >> progress_real1.txt & exit /b 3)
echo dataset done %time% >> progress_real1.txt
cd yolov7
"%PY%" train.py --device 0 --workers 2 --batch-size 16 --data C:\Users\waipj\fire_retrain7\ds7_real1\data.yaml --img 576 576 --cfg C:\Users\waipj\fire_retrain7\cfg\yolov7-tiny-fire7.yaml --hyp C:\Users\waipj\fire_retrain7\cfg\hyp.real1.yaml --weights C:\Users\waipj\fire_retrain7\runs\small7_v6\weights\best.pt --epochs 60 --project C:\Users\waipj\fire_retrain7\runs --name small7_real1 --exist-ok --cache-images > C:\Users\waipj\fire_retrain7\logs\train_real1.log 2>&1 || (echo train fail >> ..\progress_real1.txt)
cd ..
echo train done %time% >> progress_real1.txt
set RT_TAG=_real1
"%PY%" small_retrain_pc.py eval > stage_eval_real1.txt 2>&1
"%PY%" -c "import small_retrain_pc as s; s.TAG='_real1'; s.DSTAG='_real1'; s.evaluate(r'C:\Users\waipj\fire_retrain7\runs\small7_v6\weights\best.pt','v6base',True)" > stage_eval_v6_on_real1.txt 2>&1
echo ALLDONE %time% >> progress_real1.txt
