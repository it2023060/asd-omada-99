/**
 * Λειτουργίες frontend για τον ανασχεδιασμένο κατάλογο OPAC της Βιβλιοθήκης ΓΓΕΕ.
 * Καλύπτει προσβάσιμη πλοήγηση κινητού και CRUD κλήσεις (POST/PUT/DELETE) στο API.
 */

(function () {
  "use strict";

  const statusBanner = document.getElementById("global-status");
  const navListCount = document.getElementById("nav-list-count");
  const navToggle = document.getElementById("nav-toggle");
  const primaryNav = document.getElementById("primary-nav");

  function showStatus(message, type) {
    if (!statusBanner) {
      return;
    }
    statusBanner.textContent = message;
    statusBanner.classList.remove("is-success", "is-error");
    statusBanner.classList.add(type === "error" ? "is-error" : "is-success");
    statusBanner.hidden = false;
  }

  function updateListCount(delta) {
    if (!navListCount) {
      return;
    }
    const current = parseInt(navListCount.textContent || "0", 10);
    const next = Math.max(0, current + delta);
    navListCount.textContent = String(next);
    navListCount.setAttribute("aria-label", `Αποθηκευμένα βιβλία: ${next}`);

    const listPageCount = document.getElementById("reading-list-count");
    if (listPageCount) {
      listPageCount.innerHTML = `Σύνολο: <strong>${next}</strong> εγγραφές`;
    }
  }

  async function apiRequest(url, options) {
    const response = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    let data = {};
    try {
      data = await response.json();
    } catch (_err) {
      data = {};
    }
    if (!response.ok) {
      throw new Error(data.error || "Παρουσιάστηκε σφάλμα επικοινωνίας με τον εξυπηρετητή.");
    }
    return data;
  }

  // Μενού πλοήγησης για μικρές οθόνες (<= 859px)
  if (navToggle && primaryNav) {
    navToggle.addEventListener("click", () => {
      const isOpen = primaryNav.classList.toggle("is-open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // Κουμπιά προσθήκης / αφαίρεσης στις κάρτες βιβλίων (event delegation)
  document.addEventListener("click", async (event) => {
    const addBtn = event.target.closest("[data-add-book]");
    if (addBtn) {
      const bookId = parseInt(addBtn.dataset.addBook, 10);
      const bookTitle = addBtn.dataset.bookTitle || "βιβλίο";
      addBtn.disabled = true;
      try {
        const created = await apiRequest("/api/reading-list", {
          method: "POST",
          body: JSON.stringify({ book_id: bookId, note: "", priority: "medium" }),
        });
        addBtn.classList.remove("btn-outline");
        addBtn.classList.add("btn-saved");
        addBtn.textContent = "✓ Στη λίστα μου";
        delete addBtn.dataset.addBook;
        addBtn.dataset.removeItem = String(created.item_id);
        addBtn.dataset.bookId = String(bookId);
        updateListCount(1);
        showStatus(`Το βιβλίο «${bookTitle}» προστέθηκε στη λίστα ανάγνωσης.`, "success");
      } catch (err) {
        showStatus(err.message, "error");
      } finally {
        addBtn.disabled = false;
      }
      return;
    }

    const removeBtn = event.target.closest("[data-remove-item]");
    if (removeBtn) {
      const itemId = parseInt(removeBtn.dataset.removeItem, 10);
      const bookId = removeBtn.dataset.bookId;
      const bookTitle = removeBtn.dataset.bookTitle || "βιβλίο";
      const removeCardId = removeBtn.dataset.removeCard;
      const shouldReload = removeBtn.dataset.reload === "true";

      removeBtn.disabled = true;
      try {
        await apiRequest(`/api/reading-list/${itemId}`, { method: "DELETE" });
        updateListCount(-1);

        if (shouldReload) {
          window.location.reload();
          return;
        }

        if (removeCardId) {
          const card = document.getElementById(removeCardId);
          if (card) {
            card.remove();
          }
          const stack = document.getElementById("reading-list-stack");
          if (stack && stack.children.length === 0) {
            stack.outerHTML = `
              <div class="empty-state">
                <h3>Η λίστα σας είναι άδεια</h3>
                <p>Αναζητήστε βιβλία και πατήστε «+ Στη λίστα μου» για να τα κρατήσετε συγκεντρωμένα.</p>
                <a class="btn btn-primary" href="/">Αναζήτηση στον κατάλογο</a>
              </div>
            `;
          }
        } else {
          removeBtn.classList.remove("btn-saved");
          removeBtn.classList.add("btn-outline");
          removeBtn.textContent = "+ Στη λίστα μου";
          delete removeBtn.dataset.removeItem;
          removeBtn.dataset.addBook = String(bookId);
        }

        showStatus(`Το βιβλίο «${bookTitle}» αφαιρέθηκε από τη λίστα ανάγνωσης.`, "success");
      } catch (err) {
        showStatus(err.message, "error");
      } finally {
        removeBtn.disabled = false;
      }
    }
  });

  // Φόρμα προσθήκης με σημείωση & προτεραιότητα (σελίδα λεπτομερειών βιβλίου)
  document.addEventListener("submit", async (event) => {
    const addForm = event.target.closest("[data-add-book-form]");
    if (addForm) {
      event.preventDefault();
      const bookId = parseInt(addForm.dataset.addBookForm, 10);
      const bookTitle = addForm.dataset.bookTitle || "βιβλίο";
      const formData = new FormData(addForm);
      const submitBtn = addForm.querySelector('button[type="submit"]');
      if (submitBtn) {
        submitBtn.disabled = true;
      }
      try {
        await apiRequest("/api/reading-list", {
          method: "POST",
          body: JSON.stringify({
            book_id: bookId,
            note: String(formData.get("note") || "").trim(),
            priority: String(formData.get("priority") || "medium"),
          }),
        });
        showStatus(`Το βιβλίο «${bookTitle}» προστέθηκε στη λίστα. Ανανέωση προβολής...`, "success");
        window.location.reload();
      } catch (err) {
        showStatus(err.message, "error");
        if (submitBtn) {
          submitBtn.disabled = false;
        }
      }
      return;
    }

    // Φόρμα ενημέρωσης σημείωσης & προτεραιότητας (PUT)
    const updateForm = event.target.closest("[data-update-item-form]");
    if (updateForm) {
      event.preventDefault();
      const itemId = parseInt(updateForm.dataset.updateItemForm, 10);
      const formData = new FormData(updateForm);
      const priority = String(formData.get("priority") || "medium");
      const submitBtn = updateForm.querySelector('button[type="submit"]');
      if (submitBtn) {
        submitBtn.disabled = true;
      }
      try {
        await apiRequest(`/api/reading-list/${itemId}`, {
          method: "PUT",
          body: JSON.stringify({
            note: String(formData.get("note") || "").trim(),
            priority,
          }),
        });
        const card = document.getElementById(`list-item-${itemId}`);
        if (card) {
          const badge = card.querySelector(".badge-priority-high, .badge-priority-medium, .badge-priority-low");
          if (badge) {
            badge.classList.remove("badge-priority-high", "badge-priority-medium", "badge-priority-low");
            const labels = {
              high: ["badge-priority-high", "Προτεραιότητα: Υψηλή"],
              medium: ["badge-priority-medium", "Προτεραιότητα: Μεσαία"],
              low: ["badge-priority-low", "Προτεραιότητα: Χαμηλή"],
            };
            const [cls, label] = labels[priority] || labels.medium;
            badge.classList.add(cls);
            badge.textContent = label;
          }
        }
        showStatus("Οι αλλαγές αποθηκεύτηκαν επιτυχώς.", "success");
      } catch (err) {
        showStatus(err.message, "error");
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
        }
      }
    }
  });
})();
