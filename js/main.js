document.querySelectorAll(".Delete form").forEach((form) => {
    form.addEventListener("submit", (event) => {
        if (!confirm("Do you want to delete this problem?")) {
            event.preventDefault();
        }
    });
});