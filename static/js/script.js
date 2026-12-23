
document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector("form");

    if (form) {
        form.addEventListener("submit", function (event) {
            const name = document.querySelector('[name="name"]').value.trim();
            const email = document.querySelector('[name="email"]').value.trim();
            const phone = document.querySelector('[name="phone"]').value.trim();

            if (name.length < 3) {
                alert("Student name must contain at least 3 characters.");
                event.preventDefault();
                return;
            }

            if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
                alert("Please enter a valid email address.");
                event.preventDefault();
                return;
            }

            if (!/^[0-9]{10}$/.test(phone)) {
                alert("Phone number must contain exactly 10 digits.");
                event.preventDefault();
                return;
            }
        });
    }
});
