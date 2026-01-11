// Select all checkbox functionality
document.addEventListener('DOMContentLoaded', function() {
    const selectAllCheckbox = document.getElementById('select-all');
    const transactionCheckboxes = document.querySelectorAll('.txn-checkbox');

    if (selectAllCheckbox) {
        selectAllCheckbox.addEventListener('change', function() {
            transactionCheckboxes.forEach(checkbox => {
                checkbox.checked = selectAllCheckbox.checked;
            });
            updateSelectedCount();
        });

        // Update select-all state when individual checkboxes change
        transactionCheckboxes.forEach(checkbox => {
            checkbox.addEventListener('change', function() {
                const allChecked = Array.from(transactionCheckboxes).every(cb => cb.checked);
                const someChecked = Array.from(transactionCheckboxes).some(cb => cb.checked);
                selectAllCheckbox.checked = allChecked;
                selectAllCheckbox.indeterminate = someChecked && !allChecked;
                updateSelectedCount();
            });
        });
    }

    function updateSelectedCount() {
        const selectedCount = Array.from(transactionCheckboxes).filter(cb => cb.checked).length;
        const selectAllLabel = document.querySelector('label[for="select-all"], .checkbox-label');
        if (selectAllLabel && selectAllLabel.textContent.includes('Select')) {
            const text = selectedCount > 0
                ? `Select All (${selectedCount} selected)`
                : 'Select All';
            selectAllLabel.innerHTML = `<input type="checkbox" id="select-all"${selectAllCheckbox.checked ? ' checked' : ''}> ${text}`;
            // Re-bind the event
            const newSelectAll = document.getElementById('select-all');
            if (newSelectAll) {
                newSelectAll.addEventListener('change', function() {
                    transactionCheckboxes.forEach(checkbox => {
                        checkbox.checked = newSelectAll.checked;
                    });
                    updateSelectedCount();
                });
            }
        }
    }

    // Keyboard shortcuts
    document.addEventListener('keydown', function(e) {
        // Ctrl/Cmd + A to select all (when not in input)
        if ((e.ctrlKey || e.metaKey) && e.key === 'a' &&
            !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) {
            e.preventDefault();
            if (selectAllCheckbox) {
                selectAllCheckbox.checked = !selectAllCheckbox.checked;
                selectAllCheckbox.dispatchEvent(new Event('change'));
            }
        }
    });

    // Confirm before bulk actions
    const bulkForm = document.getElementById('transactions-form');
    if (bulkForm) {
        bulkForm.addEventListener('submit', function(e) {
            const selectedCount = Array.from(transactionCheckboxes).filter(cb => cb.checked).length;
            if (selectedCount === 0) {
                e.preventDefault();
                alert('Please select at least one transaction.');
            }
        });
    }

    // Auto-hide flash messages after 5 seconds
    const flashMessages = document.querySelectorAll('.flash');
    flashMessages.forEach(flash => {
        setTimeout(() => {
            flash.style.transition = 'opacity 0.5s';
            flash.style.opacity = '0';
            setTimeout(() => flash.remove(), 500);
        }, 5000);
    });
});
