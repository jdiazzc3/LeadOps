/**
 * LeadsOps CRM Dashboard - Main JS
 */

document.addEventListener('DOMContentLoaded', () => {
    initSidebar();
    initGlobalSearch();
});

/* ---------- Sidebar Toggle (Mobile) ---------- */
function initSidebar() {
    const toggle = document.getElementById('sidebarToggle');
    const sidebar = document.querySelector('.sidebar');
    const overlay = document.getElementById('sidebarOverlay');

    if (toggle && sidebar) {
        toggle.addEventListener('click', () => {
            sidebar.classList.toggle('open');
            if (overlay) overlay.classList.toggle('show');
        });
    }

    if (overlay) {
        overlay.addEventListener('click', () => {
            sidebar.classList.remove('open');
            overlay.classList.remove('show');
        });
    }
}

/* ---------- Global Search ---------- */
function initGlobalSearch() {
    const input = document.getElementById('globalSearch');
    if (!input) return;

    let debounce;
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            const q = input.value.trim();
            if (q) {
                window.location.href = `/dashboard/conversations?search=${encodeURIComponent(q)}`;
            }
        }
    });
}
