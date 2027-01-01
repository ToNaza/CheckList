var versionText = 'v 0.5';

// Версія ГАЙДА. Збільшуйте її (1 -> 2 -> 3…) ТІЛЬКИ коли вийшла зміна, яку треба пояснити людям
// (нова функція, інший спосіб керування). Дрібні виправлення — лише versionText вище.
// Усім, у кого «побачена версія» менша за цю, один раз покажеться вікно «Вийшло оновлення».
// Нові користувачі вікно не бачать (вони й так проходять знайомство).
var guideVersion = 1;

// Куди веде «Ознайомитись» у вікні оновлення (документ зі списком змін)
var updatesUrl = 'https://docs.google.com/document/d/1sVg_m3QKObVw8dopKWsG5JNVOUx0zKF19Y5BSxzbD5Y/edit?usp=sharing';

function setVersionText() {
    var versionElement = document.getElementById('versionInfo');

    if (versionElement && versionText) {
        versionElement.textContent = versionText;
    }
}

window.addEventListener('load', setVersionText);