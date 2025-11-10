// Pastikan install library: HX711 by Bogde
#include "HX711.h"

#define DOUT  4   // ganti sesuai pinmu
#define SCK   5   // ganti sesuai pinmu

HX711 scale;

void setup() {
  Serial.begin(115200);
  delay(500);
  scale.begin(DOUT, SCK);
  Serial.println("HX711 Diagnostic & Auto Calibration");
  Serial.println("1) Pastikan platform KOSONG, tunggu stabil, tekan ENTER di Serial Monitor.");
  Serial.println("2) Setelah tare, letakkan berat yang diketahui (gram), lalu tekan ENTER lagi.");
  Serial.println();
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      // Step 1: tare with empty platform
      Serial.println("Tare (kosong)...");
      scale.tare(20); // rata-rata 20 bacaan
      long zero_raw = scale.get_value(20);
      Serial.print("Raw (kosong) = ");
      Serial.println(zero_raw);

      Serial.println("Sekarang letakkan beban yang diketahui (misal 330 g).");
      Serial.println("Setelah stabil, tekan ENTER lagi.");
      // wait next enter
      while (!Serial.available()) { delay(100); }
      // clear input
      while (Serial.available()) Serial.read();

      long loaded_raw = scale.get_value(20);
      Serial.print("Raw (dengan beban) = ");
      Serial.println(loaded_raw);

      long diff = loaded_raw - zero_raw;
      Serial.print("Delta raw = ");
      Serial.println(diff);

      Serial.println("Masukkan massa beban tersebut dalam GRAM (misal 330), lalu ENTER:");
      String s = "";
      while (s.length() == 0) {
        if (Serial.available()) {
          s = Serial.readStringUntil('\n');
          s.trim();
        }
      }
      float grams = s.toFloat();
      if (grams <= 0) {
        Serial.println("Nilai massa tidak valid.");
      } else {
        float calibration_factor = (float)diff / grams;
        Serial.print("Computed calibration factor (raw per gram) = ");
        Serial.println(calibration_factor, 6);
        Serial.println("Gunakan nilai ini di scale.set_scale(calibration_factor) untuk mendapatkan bacaan dalam gram.");
      }

      Serial.println("\nSelesai. Reset device atau ulangi jika perlu.\n");
    }
  }
}
