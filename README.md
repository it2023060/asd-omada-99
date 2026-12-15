# Συμβόλαιο API (API Contract) – Κατάλογος Βιβλιοθήκης (OPAC)

Όλα τα αιτήματα και οι απαντήσεις ανταλλάσσονται σε μορφή `application/json`. Η αυθεντικοποίηση διατηρείται αυτόματα μέσω session cookie.

## 1. Λογαριασμοί Αναγνωστών (Authentication)

| Μέθοδος | Διαδρομή | Σώμα (JSON) | Επιτυχία | Σφάλματα |
| :--- | :--- | :--- | :--- | :--- |
| **POST** | `/api/register` | `name, email, password` | `201` `{id, name, email, card_number}` (και σύνδεση) | `400` (κενό όνομα, άκυρο email, κωδικός < 8 χαρακτήρες), `409` (το email υπάρχει) |
| **POST** | `/api/login` | `email, password` | `200` `{id, name, email, card_number}` | `401` «Λάθος email ή κωδικός.» |
| **POST** | `/api/logout` | – | `200` `{message}` | – |
| **GET** | `/api/me` | – | `200` `{id, name, email, card_number}` | `401` (κανείς συνδεδεμένος) |

## 2. Κατάλογος & Αναζήτηση Βιβλίων (Public Catalog)

| Μέθοδος | Διαδρομή | Query Params / Σώμα | Επιτυχία | Σφάλματα |
| :--- | :--- | :--- | :--- | :--- |
| **GET** | `/api/books` | `?q=...&category=...&available=true` | `200` `[{id, isbn, title, author, year, category, available_copies}]` | `400` (άκυρες παράμετροι) |
| **GET** | `/api/books/<id>` | – | `200` `{id, isbn, title, author, publisher, year, summary, total_copies, available_copies}` | `404` (το βιβλίο δεν βρέθηκε) |

## 3. Δανεισμοί & Κρατήσεις Βιβλίων (Loans & Holds)

| Μέθοδος | Διαδρομή | Σώμα (JSON) | Επιτυχία | Σφάλματα |
| :--- | :--- | :--- | :--- | :--- |
| **GET** | `/api/my-loans` | – | `200` `[{loan_id, book_id, title, author, borrow_date, due_date, renewals_left}]` | `401` (μη συνδεδεμένος) |
| **GET** | `/api/my-holds` | – | `200` `[{hold_id, book_id, title, author, hold_date, status}]` (π.χ. «Αναμονή», «Έτοιμο για παραλαβή») | `401` (μη συνδεδεμένος) |
| **POST** | `/api/holds` | `book_id` | `201` `{hold_id, message}` (κράτηση βιβλίου) | `400`, `401`, `404` (δεν υπάρχει το βιβλίο), `409` (έχετε ήδη κράτηση/δανεισμό για αυτό το βιβλίο) |
| **PUT** | `/api/loans/<loan_id>/renew` | – | `200` `{new_due_date, renewals_left, message}` (ανανέωση δανεισμού) | `401`, `403` (όχι δικός σας δανεισμός), `404`, `409` (δεν επιτρέπεται ανανέωση / υπάρχει κράτηση από άλλον) |
| **DELETE** | `/api/holds/<hold_id>` | – | `200` `{message}` (ακύρωση κράτησης βιβλίου) | `401`, `403` (όχι δική σας κράτηση), `404` |