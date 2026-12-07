/* Shared keyboard behavior for both response details and account dialogs. */
(() => {
    const selectors = 'button:not([disabled]),a[href],input:not([disabled]),select,textarea,[tabindex="0"]';
    for (const overlay of document.querySelectorAll('.account-overlay,.analysis-overlay')) {
        let wasOpen = false, previousFocus = null;
        const open = () => overlay.classList.contains('analysis-overlay') ? overlay.classList.contains('open') : !overlay.hidden;
        new MutationObserver(() => {
            const isOpen = open();
            if (isOpen && !wasOpen) {
                previousFocus = document.activeElement;
                overlay.querySelector(selectors)?.focus();
            } else if (!isOpen && wasOpen && previousFocus?.isConnected) previousFocus.focus();
            wasOpen = isOpen;
        }).observe(overlay,{attributes:true,attributeFilter:['hidden','class']});
        overlay.addEventListener('keydown',event => {
            if (event.key !== 'Tab' || !open()) return;
            const controls=[...overlay.querySelectorAll(selectors)].filter(x=>x.getClientRects().length);
            if (!controls.length) return;
            const first=controls[0],last=controls.at(-1);
            if (event.shiftKey && document.activeElement===first) {event.preventDefault();last.focus();}
            else if (!event.shiftKey && document.activeElement===last) {event.preventDefault();first.focus();}
        });
    }
})();
