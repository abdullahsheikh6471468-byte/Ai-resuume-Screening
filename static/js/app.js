// Sidebar toggle for mobile
document.addEventListener('DOMContentLoaded', () => {
  const toggle = document.getElementById('sidebarToggle');
  const sidebar = document.getElementById('sidebar');
  if (toggle && sidebar) {
    toggle.addEventListener('click', () => sidebar.classList.toggle('open'));
  }

  // Tab navigation (candidate profile page)
  document.querySelectorAll('.tab-link').forEach(tab => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.tab;
      document.querySelectorAll('.tab-link').forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
      tab.classList.add('active');
      document.getElementById(target).classList.add('active');
    });
  });

  // Auto-dismiss flash messages
  setTimeout(() => {
    document.querySelectorAll('.flash').forEach(f => {
      f.style.transition = 'opacity 0.4s';
      f.style.opacity = '0';
      setTimeout(() => f.remove(), 400);
    });
  }, 5000);
});

// Email generator modal logic (used on candidate_profile.html)
function generateEmail(applicationId, emailType) {
  const modal = document.getElementById('emailModal');
  const subjectEl = document.getElementById('emailSubject');
  const bodyEl = document.getElementById('emailBody');
  subjectEl.value = 'Generating...';
  bodyEl.value = '';
  modal.classList.add('open');

  fetch(`/candidates/${applicationId}/generate-email`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: `email_type=${encodeURIComponent(emailType)}`
  })
    .then(res => res.json())
    .then(data => {
      subjectEl.value = data.subject;
      bodyEl.value = data.body;
    })
    .catch(() => {
      subjectEl.value = 'Error generating email';
    });
}

function closeEmailModal() {
  document.getElementById('emailModal').classList.remove('open');
}

function copyEmailBody() {
  const subject = document.getElementById('emailSubject').value;
  const body = document.getElementById('emailBody').value;
  navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
  const btn = document.getElementById('copyEmailBtn');
  const original = btn.textContent;
  btn.textContent = 'Copied!';
  setTimeout(() => (btn.textContent = original), 1500);
}
