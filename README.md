# Reliable File Transfer over UDP

**รายวิชา 01418351 – หลักการสื่อสารคอมพิวเตอร์และการประมวลผลบนคลาวด์**  
**Computer Communications and Cloud Computing Principles**

---

## รายละเอียดโครงงาน

โปรเจ็กต์นี้พัฒนาระบบ **การส่งไฟล์ที่เชื่อถือได้ (Reliable File Transfer)** โดยใช้ UDP ซึ่งเป็นโปรโตคอลที่ไม่รับประกันความน่าเชื่อถือ โดยนักศึกษาออกแบบ *reliability mechanism* เองในชั้น Application Layer เพื่อให้ไฟล์ถูกส่งครบถ้วนและถูกต้องตามลำดับ

### วัตถุประสงค์

- เข้าใจความแตกต่างระหว่าง TCP และ UDP  
- พัฒนา reliability mechanism (Stop-and-Wait ARQ และ Sliding Window: GBN)  
- ออกแบบ application-layer protocol ที่ตรวจสอบความถูกต้องของไฟล์ได้  
- ประยุกต์ใช้ socket programming กับโจทย์จริง  
- ทำงานเป็นทีมในการออกแบบ เขียนโค้ด ทดสอบ และจัดทำเอกสาร  

---

## โครงสร้างไฟล์

```

reliable-udp/
├─ client/
│  ├─ client.py        # Client — Stop-and-Wait
│  └─ client_gbn.py    # Client — Go-Back-N (Sliding Window)
│
├─ server/
│  ├─ server.py        # Server — Stop-and-Wait
│  └─ server_gbn.py    # Server — Go-Back-N (Sliding Window)
│
├─ shared/
│  └─ proto.py         # Shared: packet format, checksum, flags, fault injection
│
├─ README.md           # คู่มือนี้
└─ .gitignore

````

> หมายเหตุ: เอกสารการออกแบบจะอยู่ใน **`DESIGN.pdf`** (แทน DESIGN.md)

---

## ขั้นตอนการใช้งาน

### 1) เตรียมสภาพแวดล้อม

- Python 3.9+  
- รองรับ Linux, macOS, Windows (ทดสอบบน Linux/macOS แล้ว)  

Clone/สร้างโฟลเดอร์ แล้ววางไฟล์ตามโครงสร้างด้านบน

---

### 2) สร้างไฟล์ทดสอบ

ตัวอย่าง: สร้างไฟล์สุ่มขนาด 5 MB  

```bash
dd if=/dev/urandom of=big.bin bs=1M count=5
````

---

### 3) รันเซิร์ฟเวอร์

**Stop-and-Wait**

```bash
PYTHONPATH=. python3 server/server.py 9000 --loss 0.01 --corrupt 0.01 --seed 123
```

**Go-Back-N (GBN)**

```bash
PYTHONPATH=. python3 server/server_gbn.py 9000 --window 8 --loss 0.01 --corrupt 0.01 --seed 123
```

---

### 4) รันไคลเอนต์

**Stop-and-Wait**

```bash
PYTHONPATH=. python3 client/client.py 127.0.0.1 9000 big.bin
```

**Go-Back-N (GBN)**

```bash
PYTHONPATH=. python3 client/client_gbn.py 127.0.0.1 9000 big.bin
```

---

### 5) ตรวจสอบความถูกต้องของไฟล์

```bash
shasum -a 256 big.bin recv_big.bin
```

ผลลัพธ์ต้อง **ตรงกัน** (SHA-256 เหมือนกัน)

---

## พารามิเตอร์ Fault Injection (server)

| Option        | คำอธิบาย                                                    |
| ------------- | ----------------------------------------------------------- |
| `--loss P`    | ความน่าจะเป็นในการ **ดรอปแพ็กเก็ต** (0.0–1.0)               |
| `--corrupt Q` | ความน่าจะเป็นในการ **flip bit แบบสุ่มใน payload** (0.0–1.0) |
| `--seed S`    | ค่า seed ของ RNG เพื่อให้การจำลอง reproducible              |

---

## พารามิเตอร์ Sliding Window (GBN server)

| Option        | คำอธิบาย                                                                                                         |
| ------------- | ---------------------------------------------------------------------------------------------------------------- |
| `--window W`  | **ขนาด Sliding Window** (จำนวนแพ็กเก็ตสูงสุดที่ส่ง outstanding ได้โดยไม่รอ ACK) ค่าเริ่มต้น = 8 แพ็กเก็ต         |
| `--timeout S` | **เวลารอ ACK ของแพ็กเก็ตแรกใน window (วินาที)** เกินกำหนดจะ timeout และ resend แพ็กเก็ตทั้งหมด ค่าเริ่มต้น = 0.5 |

> * `--window` มากขึ้น → ส่งหลายแพ็กเก็ตพร้อมกัน → throughput สูงขึ้น แต่ถ้ามี loss มากอาจ resend เยอะ
> * `--timeout` สั้นไป → resend บ่อยโดยไม่จำเป็น, นานไป → recovery จาก loss ช้า

---

## Test Matrix (สำหรับ VDO Demo)

|          เคส | ค่า                    |  ไฟล์ | คาดหวัง                           |
| -----------: | ---------------------- | ----: | --------------------------------- |
|         ปกติ | `--loss 0 --corrupt 0` |  5 MB | ส่งเร็วและถูกต้อง                 |
|     Loss 5% | `--loss 0.05`           |  5 MB | มี retransmit แต่สำเร็จ           |
|   Corrupt 5% | `--corrupt 0.05`       |  2 MB | checksum จับได้ → resend → สำเร็จ |
| Loss สูง 10% | `--loss 0.1`           | 10 MB | ส่งช้าลงแต่ยังสำเร็จ              |

---

## Mapping กับเกณฑ์การให้คะแนน

* ✅ **UDP client-server file transfer พื้นฐาน (20)**
  มี client/server ใช้งานได้จริงผ่าน UDP

* ✅ **Stop-and-Wait ARQ (20)**
  ใช้ seq/ACK + timeout + exponential backoff + duplicate handling

* ✅ **Loss/Corruption + Retransmission (20)**
  รองรับ fault injection + resend กลไกครบ

* ✅ **ตรวจสอบความถูกต้องของไฟล์ (15)**
  Per-packet checksum + ตรวจ SHA-256 หลังส่ง

* ✅ **ความอ่านง่ายของโค้ด + comment (10)**
  แยกโมดูล + คอมเมนต์เท่าที่จำเป็น

* ✅ **ความชัดเจนของ design document (15)**
  (คุณจะทำเป็น DESIGN.pdf) อธิบาย packet format, protocol, fault sim, ข้อจำกัด

* ⭐ **คะแนนพิเศษ Sliding Window (GBN/SR) (+10)**
  มี `client_gbn.py` และ `server_gbn.py` รองรับ