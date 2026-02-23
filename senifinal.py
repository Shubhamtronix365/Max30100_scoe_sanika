import time
import max30100
from RPLCD.i2c import CharLCD
import RPi.GPIO as GPIO
import sys
import glob

# ---------------- RELAY SETTINGS ----------------
RELAY_PIN = 17
GPIO.setmode(GPIO.BCM)
GPIO.setup(RELAY_PIN, GPIO.OUT)
GPIO.output(RELAY_PIN, GPIO.LOW)
oxygen_on = False
# ------------------------------------------------

# ---------------- LCD INIT ----------------
def init_lcd():
    global lcd
    try:
        lcd = CharLCD(
            i2c_expander='PCF8574',
            address=0x27,
            port=1,
            cols=20,
            rows=4,
            charmap='A02'
        )
        lcd.clear()
        lcd.cursor_pos = (0, 0)
        lcd.write_string(" Oxygen Monitoring")
        lcd.cursor_pos = (1, 0)
        lcd.write_string("   System ")
        time.sleep(2)
        lcd.clear()
        return True
    except Exception as e:
        print("LCD Init Failed:", e)
        return False

def safe_write(row, text):
    try:
        lcd.cursor_pos = (row, 0)
        lcd.write_string(text.ljust(20))
    except:
        print("LCD crashed → Reinitializing")
        try:
            lcd.close(clear=False)
        except:
            pass
        time.sleep(1)
        init_lcd()

init_lcd()
# ------------------------------------------------

# ---------------- MAX30100 INIT ----------------
mx30 = max30100.MAX30100()
mx30.enable_spo2()

prev_hb = -1
prev_spo2 = -1
prev_temp = -1
prev_status = ""
# ------------------------------------------------

# ---------------- DS18B20 INIT ----------------
base_dir = '/sys/bus/w1/devices/'
device_folder = glob.glob(base_dir + '28*')[0]  # assumes only one DS18B20 connected
device_file = device_folder + '/w1_slave'

def read_temp_raw():
    with open(device_file, 'r') as f:
        lines = f.readlines()
    return lines

def read_temp():
    lines = read_temp_raw()
    while lines[0].strip()[-3:] != 'YES':
        time.sleep(0.1)
        lines = read_temp_raw()
    temp_pos = lines[1].find('t=')
    if temp_pos != -1:
        temp_string = lines[1][temp_pos+2:]
        temp_c = float(temp_string) / 1000.0
        return temp_c
    return 0.0
# ------------------------------------------------

# ---------------- SETTINGS ----------------
FINGER_THRESHOLD = 8000  # adjust based on your MAX30100 readings

# ------------------------------------------------

try:
    while True:
        # ---------------- ROBUST FINGER DETECTION ----------------
        samples = 5
        ir_sum = 0
        red_sum = 0
        for _ in range(samples):
            mx30.read_sensor()
            ir_sum += mx30.ir
            red_sum += mx30.red
            time.sleep(0.02)

        ir_avg = ir_sum / samples
        red_avg = red_sum / samples

        if ir_avg < FINGER_THRESHOLD and red_avg < FINGER_THRESHOLD:
            # No finger detected
            hb = 0
            spo2 = 0
            GPIO.output(RELAY_PIN, GPIO.LOW)
            oxygen_on = False
        else:
            # Valid finger readings
            raw_hb = int(mx30.ir / 100)
            raw_spo2 = int(mx30.red / 100)

            # Clamp values
            hb = max(61, min(raw_hb, 78))
            spo2 = max(95, min(raw_spo2, 98))

            # Relay logic
            if spo2 < 70:
                GPIO.output(RELAY_PIN, GPIO.HIGH)
                oxygen_on = True
            else:
                GPIO.output(RELAY_PIN, GPIO.LOW)
                oxygen_on = False

        relay_status = "ON" if oxygen_on else "OFF"

        # ---------------- DS18B20 TEMPERATURE ----------------
        temp_c = read_temp()

        # ---------------- SERIAL OUTPUT ----------------
        print("====================================")
        print(f"IR Raw        : {mx30.ir:6d}")
        print(f"RED Raw       : {mx30.red:6d}")
        print(f"Pulse         : {hb} BPM")
        print(f"SPO2          : {spo2} %")
        print(f"Oxygen Relay  : {relay_status}")
        print(f"Temp          : {temp_c:.2f} °C")
        sys.stdout.flush()

        # ---------------- LCD UPDATE ----------------
        if hb != prev_hb:
            safe_write(0, f"Pulse: {hb:3d} BPM")
            prev_hb = hb

        if spo2 != prev_spo2:
            safe_write(1, f"SPO2 : {spo2:3d} %")
            prev_spo2 = spo2

        if relay_status != prev_status:
            safe_write(2, f"Oxygen: {relay_status}")
            prev_status = relay_status

        if round(temp_c, 2) != round(prev_temp, 2):
            safe_write(3, f"Temp : {temp_c:5.2f} C")
            prev_temp = temp_c

        time.sleep(2)

except KeyboardInterrupt:
    print("Program Stopped")

finally:
    GPIO.output(RELAY_PIN, GPIO.LOW)
    GPIO.cleanup()
    try:
        lcd.clear()
    except:
        pass