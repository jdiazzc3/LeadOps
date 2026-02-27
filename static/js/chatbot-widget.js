/**
 * Chatbot Widget - Analista IA
 * Chat analítico con acceso a DB para el dashboard
 */
(function () {
    'use strict';

    // ── State ──
    let isOpen = false;
    let isLoading = false;
    let history = []; // {role, content}

    const SUGGESTIONS = [
        '¿Cuál es el lead más potencial?',
        'Dame un resumen general',
        'Tasa de conversión a citas',
        '¿Cuántos leads hay activos hoy?',
        'Rendimiento de asesores',
        '¿Qué leads no tienen email?',
    ];

    // ── Build DOM ──
    function init() {
        // FAB
        const fab = el('button', { class: 'chatbot-fab', id: 'chatbotFab', title: 'Analista IA' }, '🤖');
        fab.addEventListener('click', toggle);

        // Panel
        const panel = el('div', { class: 'chatbot-panel', id: 'chatbotPanel' });
        panel.innerHTML = `
            <div class="chatbot-header">
                <div class="chatbot-header-avatar">🤖</div>
                <div class="chatbot-header-info">
                    <h3>Analista IA</h3>
                    <span>Consulta métricas, leads, asesores...</span>
                </div>
                <button class="chatbot-close" id="chatbotClose" title="Cerrar">✕</button>
            </div>
            <div class="chatbot-messages" id="chatbotMessages"></div>
            <div class="chatbot-suggestions" id="chatbotSuggestions"></div>
            <div class="chatbot-input-area">
                <textarea class="chatbot-input" id="chatbotInput"
                    placeholder="Pregúntame sobre tus datos..." rows="1"></textarea>
                <button class="chatbot-send" id="chatbotSend" title="Enviar">➤</button>
            </div>
        `;

        document.body.appendChild(fab);
        document.body.appendChild(panel);

        // Events
        document.getElementById('chatbotClose').addEventListener('click', toggle);
        document.getElementById('chatbotSend').addEventListener('click', sendMessage);
        document.getElementById('chatbotInput').addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });

        // Auto-resize textarea
        const input = document.getElementById('chatbotInput');
        input.addEventListener('input', () => {
            input.style.height = 'auto';
            input.style.height = Math.min(input.scrollHeight, 80) + 'px';
        });

        renderSuggestions();
        addBotMessage('¡Hola! Soy el **Analista IA** 🤖\n\nPuedo ayudarte con métricas, análisis de leads, rendimiento de asesores y más. ¿Qué necesitas saber?');
    }

    // ── Toggle ──
    function toggle() {
        isOpen = !isOpen;
        const panel = document.getElementById('chatbotPanel');
        const fab = document.getElementById('chatbotFab');
        panel.classList.toggle('open', isOpen);
        fab.classList.remove('has-unread');
        if (isOpen) {
            setTimeout(() => document.getElementById('chatbotInput').focus(), 300);
        }
    }

    // ── Render suggestions ──
    function renderSuggestions() {
        const container = document.getElementById('chatbotSuggestions');
        container.innerHTML = '';
        SUGGESTIONS.forEach(text => {
            const chip = el('button', { class: 'chatbot-suggestion' }, text);
            chip.addEventListener('click', () => {
                document.getElementById('chatbotInput').value = text;
                sendMessage();
            });
            container.appendChild(chip);
        });
    }

    function hideSuggestions() {
        const s = document.getElementById('chatbotSuggestions');
        if (s) s.style.display = 'none';
    }

    // ── Send message ──
    async function sendMessage() {
        const input = document.getElementById('chatbotInput');
        const text = input.value.trim();
        if (!text || isLoading) return;

        input.value = '';
        input.style.height = 'auto';
        hideSuggestions();

        // Add user bubble
        appendBubble(text, 'user');
        history.push({ role: 'user', content: text });

        // Show typing
        isLoading = true;
        const sendBtn = document.getElementById('chatbotSend');
        sendBtn.disabled = true;
        const typing = showTyping();

        try {
            const res = await fetch('/api/v1/dashboard/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: text, history: history.slice(-10) }),
            });
            const data = await res.json();
            const answer = data.response || 'No pude procesar la consulta.';

            removeTyping(typing);
            appendBubble(answer, 'assistant');
            history.push({ role: 'assistant', content: answer });
        } catch (err) {
            removeTyping(typing);
            appendBubble('Error de conexión. Intenta de nuevo.', 'assistant');
        } finally {
            isLoading = false;
            sendBtn.disabled = false;
            input.focus();
        }
    }

    // ── Add bot welcome message ──
    function addBotMessage(text) {
        appendBubble(text, 'assistant');
    }

    // ── Append bubble ──
    function appendBubble(text, role) {
        const container = document.getElementById('chatbotMessages');
        const bubble = el('div', { class: `chatbot-msg ${role}` });
        bubble.innerHTML = role === 'assistant' ? renderMarkdown(text) : escapeHtml(text);
        container.appendChild(bubble);
        container.scrollTop = container.scrollHeight;
    }

    // ── Typing indicator ──
    function showTyping() {
        const container = document.getElementById('chatbotMessages');
        const dot = el('div', { class: 'chatbot-typing', id: 'chatbotTyping' });
        dot.innerHTML = '<span></span><span></span><span></span>';
        container.appendChild(dot);
        container.scrollTop = container.scrollHeight;
        return dot;
    }
    function removeTyping(node) {
        if (node && node.parentNode) node.parentNode.removeChild(node);
    }

    // ── Simple Markdown → HTML ──
    function renderMarkdown(md) {
        let html = escapeHtml(md);
        // Bold **text** or __text__
        html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        html = html.replace(/__(.*?)__/g, '<strong>$1</strong>');
        // Italic *text*
        html = html.replace(/\*(.*?)\*/g, '<em>$1</em>');
        // Inline code
        html = html.replace(/`(.*?)`/g, '<code>$1</code>');
        // Bullet lists (• or -)
        html = html.replace(/^[•\-]\s+(.+)$/gm, '<li>$1</li>');
        html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
        // Numbered lists
        html = html.replace(/^\d+\.\s+(.+)$/gm, '<li>$1</li>');
        // Line breaks
        html = html.replace(/\n/g, '<br>');
        // Clean up consecutive <br> before/after lists
        html = html.replace(/<br><ul>/g, '<ul>');
        html = html.replace(/<\/ul><br>/g, '</ul>');
        return html;
    }

    // ── Helpers ──
    function el(tag, attrs, text) {
        const node = document.createElement(tag);
        if (attrs) Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
        if (text) node.textContent = text;
        return node;
    }
    function escapeHtml(str) {
        const d = document.createElement('div');
        d.textContent = str;
        return d.innerHTML;
    }

    // ── Init on load ──
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
