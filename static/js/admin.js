document.querySelectorAll('[data-confirm]').forEach(button => {
  button.onclick = () => confirm('تأكيد عملية ' + button.textContent + '؟');
});
const image = document.querySelector('input[type=file][name=image]');
if (image) image.onchange = () => {
  if (!image.files.length) return;
  const preview = document.querySelector('.preview');
  preview.src = URL.createObjectURL(image.files[0]);
  preview.hidden = false;
};
