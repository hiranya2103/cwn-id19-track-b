# หลักฐานการเช่าเครื่อง · StormEye · hw-19b-w4rzne

หน้านี้รวบรวมหลังลบเครื่องแล้ว จากไฟล์ที่บันทึกไว้ขณะเครื่องทำงาน **ไม่ได้จับภาพหน้าจอ terminal แยกไว้** จึงแสดงข้อมูลชุดเดียวกันจากไฟล์ต้นทางแทน

## 1 · หน้า Instances ของ Vast.ai และ GPU ขณะเทรน

![หน้า Vast.ai และ GPU ขณะเทรน](rent/train_0025.jpg)

ภาพต้นฉบับจาก timelapse: [`train_0025.jpg`](https://github.com/hiranya2103/cwn-id19-track-b/blob/evidence-live/evidence/live/timelapse/frames/train_0025.jpg) · วิดีโอเต็ม: [`train.mp4`](https://github.com/hiranya2103/cwn-id19-track-b/blob/evidence-live/evidence/live/timelapse/train.mp4)

## 2 · ข้อมูลเครื่องจาก Vast.ai

จาก [`vast_instance_start.json`](https://github.com/hiranya2103/cwn-id19-track-b/blob/evidence-live/evidence/live/vast_instance_start.json) (ผลของ `vastai show instance 66734775 --raw`)

| instance id | ป้ายเครื่อง | สถานะ | GPU | ราคารวม disk |
|---|---|---|---|---|
| 66734775 | `hw-19b-w4rzne` | `running` | 2 × RTX 4090 | $0.822 ต่อชั่วโมง |

## 3 · GPU ขณะเทรน

จาก [`heartbeat.jsonl`](https://github.com/hiranya2103/cwn-id19-track-b/blob/evidence-live/evidence/live/heartbeat.jsonl) บรรทัดที่ 13 · `2026-12-19T05:40:13.669Z` · ช่วง `train` (recorder อ่านจาก `nvidia-smi`)

| GPU | รุ่น | uuid | การใช้งาน | หน่วยความจำ |
|---|---|---|---|---|
| 0 | NVIDIA GeForce RTX 4090 | `GPU-295ee166-2c57-5724-149e-8bfac5e56781` | 100% | 22321 / 24564 MB |
| 1 | NVIDIA GeForce RTX 4090 | `GPU-4b05251c-3578-de36-23db-1c6ecb3fcfc5` | 100% | 22321 / 24564 MB |

เทรนพร้อมกันทั้ง 2 ใบ

## 4 · 5 บรรทัดท้ายของล็อกเทรน

จาก [`train-log.csv`](../results/train/train-log.csv)

```text
tag,ts_utc,step,epoch,train_loss,lr,gpu_mem_mb
hw-19b-w4rzne,2026-12-19T05:43:09.957Z,746,2.9840,0.042567,1.157490e-08,8374
hw-19b-w4rzne,2026-12-19T05:43:10.435Z,747,2.9880,0.035924,7.408040e-09,8374
hw-19b-w4rzne,2026-12-19T05:43:10.832Z,748,2.9920,0.035157,4.167067e-09,8375
hw-19b-w4rzne,2026-12-19T05:43:11.272Z,749,2.9960,0.034612,1.852044e-09,8375
hw-19b-w4rzne,2026-12-19T05:43:11.717Z,750,3.0000,0.037769,4.630132e-10,8374
```
