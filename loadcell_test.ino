#include "HX711.h"

#define DT 4
#define SCK 5

HX711 scale;

// Masukkan hasil kalibrasi kamu di sini
float calibration_factor = 1136.033325;  // ganti sesuai hasilmu

void setup() {
  Serial.begin(115200);
  scale.begin(DT, SCK);

  scale.set_scale(calibration_factor); // gunakan nilai kalibrasi kamu
  scale.tare(); // set nol saat tidak ada beban

  Serial.println("=== MONITORING BERAT INFUS ===");
}

void loop() {
  // baca rata-rata 10 kali untuk hasil lebih stabil
  float weight = scale.get_units(10);  // hasil dalam GRAM karena kita kalibrasi pakai gram

  if (weight < 0) weight = 0;  // hindari nilai negatif kecil akibat noise

  // konversi ke mL (anggap 1 gram = 1 mL)
  float volume = weight;

  Serial.print("Berat: ");
  Serial.print(weight, 2);
  Serial.print(" g  |  Volume: ");
  Serial.print(volume, 2);
  Serial.println(" mL");

  delay(1000);
}
