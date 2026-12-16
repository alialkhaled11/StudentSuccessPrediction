
import os
import pandas as pd
import pg8000.dbapi

from sklearn.tree import DecisionTreeClassifier
from sklearn.model_selection import train_test_split

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

# Ayarlar: önce ortam değişkenleri (Docker), yoksa env.py (yerel çalıştırma)
try:
    import env
except ImportError:
    env = None


def ayar(name, default=None):
    value = os.environ.get(name)
    if value is not None:
        return value
    return getattr(env, name, default)


# PostgreSQL bağlantısı
def baglan():
    return pg8000.dbapi.connect(
        host=ayar("DB_HOST", "localhost"),
        port=int(ayar("DB_PORT", 5432)),
        database=ayar("DB_NAME", "student_db"),
        user=ayar("DB_USER", "student"),
        password=str(ayar("DB_PASSWORD"))
    )


conn = baglan()

cursor = conn.cursor()

# Verileri veritabanından oku
cursor.execute("""
    SELECT study_hours, attendance, previous_grade, passed
    FROM students
""")

rows = cursor.fetchall()

df = pd.DataFrame(
    rows,
    columns=[
        "study_hours",
        "attendance",
        "previous_grade",
        "passed"
    ]
)

print("Toplam öğrenci sayısı:", len(df))

# Eksik veri kontrolü
print("\nEKSIK VERI KONTROLU")
print(df.isnull().sum())

# Eksik verileri temizle
df = df.dropna()

print("Temizleme sonrası öğrenci sayısı:", len(df))

# Giriş ve hedef değişkenleri
X = df[["study_hours", "attendance", "previous_grade"]]
y = df["passed"]

# Eğitim ve test verilerini ayır
X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    random_state=42,
    stratify=y
)

print("Eğitim verisi:", len(X_train))
print("Test verisi:", len(X_test))

# Modeli eğit
model = DecisionTreeClassifier(random_state=42)
model.fit(X_train, y_train)

# Tahmin yap
y_pred = model.predict(X_test)

print("\nMODEL PERFORMANSI")
print("Accuracy:", round(accuracy_score(y_test, y_pred), 4))
print("Precision:", round(precision_score(y_test, y_pred, zero_division=0), 4))
print("Recall:", round(recall_score(y_test, y_pred, zero_division=0), 4))
print("F1-score:", round(f1_score(y_test, y_pred, zero_division=0), 4))

print("\nKARISIKLIK MATRISI")
print(confusion_matrix(y_test, y_pred))

# Yeni öğrenci tahmini
new_student = pd.DataFrame(
    [[5, 80, 70]],
    columns=["study_hours", "attendance", "previous_grade"]
)

prediction = int(model.predict(new_student)[0])

print(
    "\nYeni öğrenci tahmini:",
    "GECTI" if prediction == 1 else "KALDI"
)

# Tahmini PostgreSQL'e kaydet
cursor.execute("""
    INSERT INTO predictions (
        study_hours,
        attendance,
        previous_grade,
        predicted_pass
    )
    VALUES (%s, %s, %s, %s)
""", (5, 80, 70, prediction))

conn.commit()

print("Tahmin veritabanına başarıyla kaydedildi!")

cursor.close()
conn.close()


# ------------------------------------------------------------
# Web sayfası: program çalışınca tarayıcıda sonuçlar açılır
# ------------------------------------------------------------
tn, fp, fn, tp = confusion_matrix(y_test, y_pred).ravel()
metrics = {
    "total": len(df),
    "train": len(X_train),
    "test": len(X_test),
    "accuracy": round(accuracy_score(y_test, y_pred), 4),
    "precision": round(precision_score(y_test, y_pred, zero_division=0), 4),
    "recall": round(recall_score(y_test, y_pred, zero_division=0), 4),
    "f1": round(f1_score(y_test, y_pred, zero_division=0), 4),
    "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
}


# ---- Web sayfası kodu (Flask) ----
import os
import threading
import webbrowser

import pandas as pd
from flask import Flask, redirect, render_template_string, request, url_for

FEATURES = ["study_hours", "attendance", "previous_grade"]

# Form alanları için izin verilen aralıklar
LIMITS = {
    "study_hours": (0, 24),
    "attendance": (0, 100),
    "previous_grade": (0, 100),
}

PAGE = """
<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Öğrenci Başarı Tahmini</title>
<style>
  :root { --bg:#f1f5f9; --card:#ffffff; --text:#0f172a; --muted:#64748b;
          --accent:#0284c7; --ok:#15803d; --bad:#b91c1c; --line:#e2e8f0; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#0f172a; --card:#1e293b; --text:#f1f5f9; --muted:#94a3b8;
            --accent:#38bdf8; --ok:#4ade80; --bad:#f87171; --line:#334155; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", Arial, sans-serif;
         background:var(--bg); color:var(--text); line-height:1.5; }
  header { padding:28px 20px 8px; max-width:1000px; margin:0 auto; }
  header h1 { margin:0 0 4px; font-size:1.7rem; }
  header p { margin:0; color:var(--muted); }
  main { max-width:1000px; margin:0 auto; padding:16px 20px 40px;
         display:grid; gap:16px; grid-template-columns:1fr 1fr; }
  .card { background:var(--card); border:1px solid var(--line);
          border-radius:12px; padding:18px; }
  .full { grid-column:1 / -1; }
  h2 { margin:0 0 12px; font-size:1.1rem; }
  .metrics { display:grid; grid-template-columns:repeat(4, 1fr); gap:10px; }
  .metric { text-align:center; padding:12px 6px; border:1px solid var(--line);
            border-radius:10px; }
  .metric b { display:block; font-size:1.4rem; color:var(--accent); }
  .metric span { color:var(--muted); font-size:.85rem; }
  table { width:100%; border-collapse:collapse; font-size:.95rem; }
  th, td { padding:8px 10px; border-bottom:1px solid var(--line); text-align:left; }
  th { color:var(--muted); font-weight:600; }
  .cm td, .cm th { text-align:center; }
  label { display:block; margin:10px 0 4px; font-weight:600; font-size:.95rem; }
  input { width:100%; padding:9px 10px; border-radius:8px; font-size:1rem;
          border:1px solid var(--line); background:var(--bg); color:var(--text); }
  button { margin-top:14px; width:100%; padding:11px; border:0; border-radius:8px;
           background:var(--accent); color:#fff; font-size:1rem; font-weight:600;
           cursor:pointer; }
  .hint { color:var(--muted); font-size:.85rem; }
  .result { margin-top:14px; padding:12px; border-radius:10px; font-weight:600;
            border:1px solid var(--line); }
  .pass { color:var(--ok); } .fail { color:var(--bad); }
  .error { margin-top:14px; padding:12px; border-radius:10px; color:var(--bad);
           border:1px solid var(--bad); }
  @media (max-width: 760px) {
    main { grid-template-columns:1fr; }
    .metrics { grid-template-columns:repeat(2, 1fr); }
    table { display:block; overflow-x:auto; }
  }
</style>
</head>
<body>
<header>
  <h1>Öğrenci Başarı Tahmini</h1>
  <p>PostgreSQL + Makine Öğrenmesi (Karar Ağacı) · Ali Alkhaled · 240404942</p>
</header>

<main>
  {% if db_error %}
  <div class="card full error">
    <b>Veritabanı hatası:</b> {{ db_error }}<br>
    PostgreSQL konteynerinin çalıştığını ve DB_HOST / DB_PASSWORD değerlerini kontrol edin.
  </div>
  {% else %}

  <section class="card full">
    <h2>Model Performansı (test kümesi: {{ m.test }} kayıt)</h2>
    <div class="metrics">
      <div class="metric"><b>{{ m.accuracy }}</b><span>Accuracy</span></div>
      <div class="metric"><b>{{ m.precision }}</b><span>Precision</span></div>
      <div class="metric"><b>{{ m.recall }}</b><span>Recall</span></div>
      <div class="metric"><b>{{ m.f1 }}</b><span>F1-score</span></div>
    </div>
    <p class="hint">Veri doğrudan students tablosundan okunmuştur:
      toplam {{ m.total }} kayıt, eğitim {{ m.train }}, test {{ m.test }}.</p>
  </section>

  <section class="card">
    <h2>Karışıklık Matrisi</h2>
    <table class="cm">
      <tr><th></th><th>Tahmin: Kaldı</th><th>Tahmin: Geçti</th></tr>
      <tr><th>Gerçek: Kaldı</th><td>{{ m.tn }}</td><td>{{ m.fp }}</td></tr>
      <tr><th>Gerçek: Geçti</th><td>{{ m.fn }}</td><td>{{ m.tp }}</td></tr>
    </table>
  </section>

  <section class="card">
    <h2>Yeni Öğrenci Tahmini</h2>
    <form method="post" action="{{ url_for('predict') }}">
      <label for="study_hours">Çalışma süresi (saat, 0–24)</label>
      <input id="study_hours" name="study_hours" type="number" step="any"
             min="0" max="24" value="{{ form.study_hours }}" required>
      <label for="attendance">Devam oranı (%, 0–100)</label>
      <input id="attendance" name="attendance" type="number" step="any"
             min="0" max="100" value="{{ form.attendance }}" required>
      <label for="previous_grade">Önceki not (0–100)</label>
      <input id="previous_grade" name="previous_grade" type="number" step="any"
             min="0" max="100" value="{{ form.previous_grade }}" required>
      <button type="submit">Tahmin Et ve Veritabanına Kaydet</button>
    </form>
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    {% if latest %}
    <div class="result">
      Kayıt #{{ latest[0] }}:
      {{ latest[1] }} saat, %{{ latest[2] }} devam, {{ latest[3] }} not →
      {% if latest[4] == 1 %}<span class="pass">GEÇTİ</span>
      {% else %}<span class="fail">KALDI</span>{% endif %}
      (predictions tablosuna kaydedildi)
    </div>
    {% endif %}
  </section>

  <section class="card full">
    <h2>predictions Tablosu (son 10 kayıt, toplam {{ total }})</h2>
    {% if recent %}
    <table>
      <tr><th>ID</th><th>Çalışma</th><th>Devam</th><th>Önceki not</th>
          <th>Tahmin</th><th>Tarih</th></tr>
      {% for r in recent %}
      <tr>
        <td>{{ r[0] }}</td><td>{{ r[1] }}</td><td>{{ r[2] }}</td><td>{{ r[3] }}</td>
        <td>{% if r[4] == 1 %}<span class="pass">Geçti</span>
            {% else %}<span class="fail">Kaldı</span>{% endif %}</td>
        <td>{{ r[5].strftime('%Y-%m-%d %H:%M:%S') if r[5] else '' }}</td>
      </tr>
      {% endfor %}
    </table>
    {% else %}
    <p class="hint">Henüz kayıt yok. Yukarıdaki formla ilk tahmini yapın.</p>
    {% endif %}
  </section>
  {% endif %}
</main>
</body>
</html>
"""


def run_web(model, metrics, connect, port=5000):
    """main.py çalıştıktan sonra web sayfasını başlatır.

    model   : main.py içinde eğitilmiş model
    metrics : main.py içinde hesaplanan metrikler (sözlük)
    connect : yeni PostgreSQL bağlantısı döndüren fonksiyon
    """
    app = Flask(__name__)

    def read_predictions(last_id=None):
        conn = connect()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM predictions")
            total = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT id, study_hours, attendance, previous_grade,
                       predicted_pass, created_at
                FROM predictions
                ORDER BY id DESC
                LIMIT 10
                """
            )
            recent = cursor.fetchall()
            latest = None
            if last_id is not None:
                cursor.execute(
                    """
                    SELECT id, study_hours, attendance, previous_grade,
                           predicted_pass
                    FROM predictions
                    WHERE id = %s
                    """,
                    (last_id,),
                )
                latest = cursor.fetchone()
        finally:
            cursor.close()
            conn.close()
        return total, recent, latest

    def save_prediction(values, prediction):
        conn = connect()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO predictions
                    (study_hours, attendance, previous_grade, predicted_pass)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (*values, prediction),
            )
            new_id = cursor.fetchone()[0]
            conn.commit()
        finally:
            cursor.close()
            conn.close()
        return new_id

    def parse_inputs(form):
        labels = {
            "study_hours": "Çalışma süresi",
            "attendance": "Devam oranı",
            "previous_grade": "Önceki not",
        }
        values = []
        for name in FEATURES:
            raw = (form.get(name) or "").strip().replace(",", ".")
            try:
                number = float(raw)
            except ValueError:
                return None, f"{labels[name]} sayı olmalıdır."
            low, high = LIMITS[name]
            if not (low <= number <= high):
                return None, f"{labels[name]} {low} ile {high} arasında olmalıdır."
            values.append(number)
        return values, None

    def render_page(form=None, error=None, last_id=None):
        form = form or {"study_hours": 5, "attendance": 80, "previous_grade": 70}
        try:
            total, recent, latest = read_predictions(last_id)
        except Exception as exc:  # veritabanına ulaşılamadı vb.
            return render_template_string(
                PAGE, db_error=str(exc), form=form, error=error
            ), 500
        return render_template_string(
            PAGE,
            db_error=None,
            m=metrics,
            total=total,
            recent=recent,
            latest=latest,
            form=form,
            error=error,
        )

    @app.route("/")
    def index():
        return render_page(last_id=request.args.get("son", type=int))

    @app.route("/predict", methods=["POST"])
    def predict():
        values, error = parse_inputs(request.form)
        if error:
            return render_page(form=request.form, error=error), 400
        try:
            new_student = pd.DataFrame([values], columns=FEATURES)
            prediction = int(model.predict(new_student)[0])
            new_id = save_prediction(values, prediction)
        except Exception as exc:
            return render_page(form=request.form, error=f"Kayıt hatası: {exc}"), 500
        return redirect(url_for("index", son=new_id))

    print(f"\nWeb sayfası: http://localhost:{port}  (durdurmak için Ctrl+C)")
    # Docker dışında (örn. PyCharm) çalıştırılırsa tarayıcıyı otomatik aç
    if not os.path.exists("/.dockerenv"):
        threading.Timer(
            1.5, lambda: webbrowser.open(f"http://localhost:{port}")
        ).start()
    app.run(host="0.0.0.0", port=port)


run_web(model, metrics, baglan, port=int(ayar("PORT", 5000)))
