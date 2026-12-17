document.addEventListener('DOMContentLoaded', () => {
    // Small client-side enhancement: confirm before leaving a form with a selected document.
    const fileInput = document.querySelector('input[type="file"]');
    if (fileInput) {
        fileInput.addEventListener('change', () => {
            const file = fileInput.files[0];
            if (file && file.size > 2 * 1024 * 1024) {
                alert('Please choose a file smaller than 2 MB.');
                fileInput.value = '';
            }
        });
    }
});
