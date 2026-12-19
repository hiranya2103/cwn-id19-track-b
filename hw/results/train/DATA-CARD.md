# DATA-CARD · StormEye · hw-19b-w4rzne

- Dataset: Hugging Face `jonathan-roberts1/Satellite-Images-of-Hurricane-Damage` (split `train` · 10,000 ภาพ · 5,000 ต่อคลาส)
- คลาส: `damaged` = flooded or damaged buildings · `undamaged` = undamaged buildings
- กติกาแบ่ง: นับลำดับในแต่ละคลาสตามลำดับไฟล์ · train = ลำดับ 401–2,400 · validation = ลำดับ 2,401–2,650 · ไม่ใช้ลำดับ 1–400 และตั้งแต่ 2,651
- เป้าหมายคำตอบ: `label` จากชุดข้อมูล และ `summary_th` สุ่มจากแม่แบบ 4 ประโยคต่อคลาส · seed 2356276125

| split | ภาพ | `damaged` | `undamaged` | ช่วงลำดับ | ขนาดภาพ (px) | ความยาว `summary_th` (ตัวอักษร) |
|---|---|---|---|---|---|---|
| train | 4000 | 2000 | 2000 | 401–2400 | 128×128 | 44–62 |
| val | 500 | 250 | 250 | 2401–2650 | 128×128 | 44–62 |
| รวม | 4500 | | | | | |

- sha256 ของภาพที่ซ้ำกันระหว่าง train กับ validation: 0 · ภาพซ้ำภายใน train: 4
- รายการ `id` และ sha256 ของทุกภาพอยู่ใน `split.json` · ตรวจซ้ำด้วย `prepare.py --check` แล้วตรงกติกา
