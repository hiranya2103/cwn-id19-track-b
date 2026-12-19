# serve · เปิด vLLM และ NGINX บนเครื่องที่เช่า

โค้ดรวมอยู่ใน [`../loadgen/loadgen.py`](../loadgen/loadgen.py) คำสั่งย่อย `serve` และ `nginx-conf` เพื่อให้เปิดระบบ ยิงโหลด และทำ Failover ด้วยค่าชุดเดียวกัน

```bash
python3 ai/loadgen/loadgen.py serve up c3 --adapter ~/hw/results/train/weights/adapter
python3 ai/loadgen/loadgen.py nginx-conf c3 --install-key --install
python3 ai/loadgen/loadgen.py serve status
python3 ai/loadgen/loadgen.py serve down
```

`c1` = 1 replica ทีละคำขอ · `c2` = 1 replica แบบ Continuous Batching · `c3` = 2 replica (8001 = GPU 0 · 8002 = GPU 1) · ลำดับงานทั้งหมดอยู่ใน [RUNBOOK](../RUNBOOK.md)
