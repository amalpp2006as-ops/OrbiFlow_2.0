(function () {
    function initializeNotifications() {

        const bell = document.getElementById('notificationBell');
        const panel = document.getElementById('notificationPanel');
        const close = document.getElementById('notificationClose');
        const clearAll = document.getElementById('notificationClearAll');
        const menuButton = document.getElementById('notificationMenuButton');
        const menu = document.getElementById('notificationMenu');
        const list = document.getElementById('notificationList');
        const soundToggle = document.getElementById('notificationSoundToggle');

        const sendOpen = document.getElementById('notificationSendOpen');
        const sendForm = document.getElementById('notificationSendForm');
        const broadcastForm = document.getElementById('notificationBroadcastForm');
        const sendCancel = document.getElementById('notificationSendCancel');
        const sendStatus = document.getElementById('notificationSendStatus');

        if (!bell || !panel || !list) {
            console.error('Notification elements not found. Check notification HTML IDs.');
            return;
        }

        const feedUrl = '/notifications/feed/';

        const knownIds = new Set();
        const selectedIds = new Set();

        let notifications = [];
        let firstLoad = true;
        let selectionMode = false;
        let socket = null;
        let reconnectTimer = null;
        let reconnectDelay = 1000;
        let manuallyClosed = false;

        // ---------------------------------------------
        // VISIBILITY CONTROL
        // ---------------------------------------------

        function showElement(element, displayValue = 'block') {
            if (!element) return;

            element.hidden = false;
            element.style.display = displayValue;
        }

        function hideElement(element) {
            if (!element) return;

            element.hidden = true;
            element.style.display = 'none';
        }

        function openPanel() {
            showElement(panel, 'flex');

            bell.setAttribute('aria-expanded', 'true');

            if (menu) {
                hideElement(menu);
            }

            loadNotifications();
        }

        function closePanel() {
            hideElement(panel);

            bell.setAttribute('aria-expanded', 'false');

            if (menu) {
                hideElement(menu);
            }
        }

        function togglePanel() {
            const isOpen =
                !panel.hidden &&
                panel.style.display !== 'none';

            if (isOpen) {
                closePanel();
            } else {
                openPanel();
            }
        }

        // Start with panel closed.
        hideElement(panel);

        if (menu) {
            hideElement(menu);
        }

        if (sendForm) {
            hideElement(sendForm);
        }

        // ---------------------------------------------
        // CSRF
        // ---------------------------------------------

        function getCookie(name) {
            const cookies = document.cookie.split(';');

            for (const cookie of cookies) {
                const trimmed = cookie.trim();

                if (trimmed.startsWith(name + '=')) {
                    return decodeURIComponent(
                        trimmed.substring(name.length + 1)
                    );
                }
            }

            return '';
        }

        function getPostHeaders() {
            return {
                'X-CSRFToken': getCookie('csrftoken'),
                'X-Requested-With': 'XMLHttpRequest'
            };
        }

        // ---------------------------------------------
        // SOUND
        // ---------------------------------------------

        if (soundToggle) {

            soundToggle.checked =
                localStorage.getItem('notificationSound') === 'true';

            soundToggle.addEventListener('change', function () {
                localStorage.setItem(
                    'notificationSound',
                    String(this.checked)
                );
            });
        }

        function playNotificationSound(priority) {

            if (!soundToggle || !soundToggle.checked) return;

            const AudioContextClass =
                window.AudioContext || window.webkitAudioContext;

            if (!AudioContextClass) return;

            try {
                const audio = new AudioContextClass();
                const oscillator = audio.createOscillator();
                const gain = audio.createGain();

                const frequencies = {
                    URGENT: 880,
                    IMPORTANT: 660,
                    GENERAL: 440
                };

                oscillator.frequency.value =
                    frequencies[priority] || frequencies.GENERAL;

                oscillator.type = 'sine';

                gain.gain.value = 0.08;

                oscillator.connect(gain);
                gain.connect(audio.destination);

                oscillator.start();
                oscillator.stop(audio.currentTime + 0.18);

                oscillator.onended = function () {
                    audio.close();
                };

            } catch (error) {
                console.warn('Notification sound unavailable:', error);
            }
        }

        // ---------------------------------------------
        // COUNTS
        // ---------------------------------------------

        function updateCounts(counts = {}) {

            const total = document.getElementById('notificationTotal');
            const urgent = document.getElementById('urgentCount');
            const important = document.getElementById('importantCount');
            const general = document.getElementById('generalCount');
            const summary = document.getElementById('notificationSummary');

            if (total) {
                total.textContent = counts.total || 0;
            }

            if (urgent) {
                urgent.textContent = counts.urgent || 0;
            }

            if (important) {
                important.textContent = counts.important || 0;
            }

            if (general) {
                general.textContent = counts.general || 0;
            }

            if (summary) {
                summary.textContent =
                    (counts.total || 0) + ' unread notifications';
            }
        }

        // ---------------------------------------------
        // TIMESTAMP
        // ---------------------------------------------

        function formatTimestamp(value) {

            if (!value) return '';

            const date = new Date(value);

            if (Number.isNaN(date.getTime())) return '';

            return new Intl.DateTimeFormat(undefined, {
                day: 'numeric',
                month: 'short',
                hour: 'numeric',
                minute: '2-digit'
            }).format(date);
        }

        // ---------------------------------------------
        // NOTIFICATION LIST
        // ---------------------------------------------

        function renderNotifications(items) {

            list.replaceChildren();

            list.classList.toggle('selection-mode', selectionMode);

            if (!items.length) {

                selectedIds.clear();

                const empty = document.createElement('div');

                empty.className = 'notification-empty';

                empty.textContent = 'You have no notifications.';

                list.appendChild(empty);

                return;
            }

            const toolbar = document.createElement('div');

            toolbar.className = 'notification-selection-toolbar';

            const selectButton = document.createElement('button');

            selectButton.type = 'button';

            selectButton.textContent =
                selectionMode ? 'Cancel' : 'Select';

            selectButton.addEventListener('click', function () {

                selectionMode = !selectionMode;

                if (!selectionMode) {
                    selectedIds.clear();
                }

                renderNotifications(notifications);
            });

            toolbar.appendChild(selectButton);

            if (selectionMode) {

                const deleteSelected = document.createElement('button');

                deleteSelected.type = 'button';

                deleteSelected.textContent = 'Delete Selected';

                deleteSelected.disabled = selectedIds.size === 0;

                deleteSelected.addEventListener(
                    'click',
                    deleteSelectedNotifications
                );

                toolbar.appendChild(deleteSelected);
            }

            list.appendChild(toolbar);

            items.forEach(function (item) {

                const element = document.createElement('div');

                element.className =
                    'notification-item ' +
                    String(item.priority || 'GENERAL').toLowerCase() +
                    (item.is_read ? '' : ' unread');

                // Checkbox

                const checkbox = document.createElement('input');

                checkbox.type = 'checkbox';

                checkbox.className = 'notification-select';

                checkbox.checked = selectedIds.has(item.id);

                checkbox.hidden = !selectionMode;

                checkbox.setAttribute(
                    'aria-label',
                    'Select notification'
                );

                checkbox.addEventListener('change', function () {

                    if (this.checked) {
                        selectedIds.add(item.id);
                    } else {
                        selectedIds.delete(item.id);
                    }

                    const deleteButton = toolbar.querySelector(
                        'button:last-child'
                    );

                    if (selectionMode && deleteButton) {
                        deleteButton.disabled = selectedIds.size === 0;
                    }
                });

                // Content

                const content = document.createElement(
                    item.link ? 'a' : 'div'
                );

                content.className = 'notification-content';

                if (item.link) {
                    content.href = item.link;
                }

                const heading = document.createElement('div');

                heading.className = 'notification-heading';

                const dot = document.createElement('span');

                dot.className =
                    'notification-priority-dot ' +
                    String(item.priority || 'GENERAL').toLowerCase();

                const title = document.createElement('strong');

                title.textContent = item.title || 'Notification';

                heading.append(dot, title);

                const message = document.createElement('p');

                message.textContent = item.message || '';

                const timestamp = document.createElement('small');

                timestamp.className = 'notification-timestamp';

                timestamp.textContent = formatTimestamp(item.created_at);

                content.append(heading, message, timestamp);

                if (!item.is_read) {

                    content.addEventListener('click', function () {
                        markAsRead(item.id);
                    });
                }

                // Delete button

                const deleteButton = document.createElement('button');

                deleteButton.type = 'button';

                deleteButton.className = 'notification-delete';

                deleteButton.textContent = '×';

                deleteButton.title = 'Delete notification';

                deleteButton.setAttribute(
                    'aria-label',
                    'Delete notification'
                );

                deleteButton.addEventListener('click', function (event) {

                    event.preventDefault();

                    event.stopPropagation();

                    deleteNotification(item.id);
                });

                element.append(
                    checkbox,
                    content,
                    deleteButton
                );

                list.appendChild(element);
            });
        }

        // ---------------------------------------------
        // LOAD NOTIFICATIONS
        // ---------------------------------------------

        async function loadNotifications() {

            try {

                const response = await fetch(feedUrl, {
                    credentials: 'same-origin',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest'
                    }
                });

                if (!response.ok) {
                    throw new Error('Notification request failed: ' + response.status);
                }

                const data = await response.json();

                if (!Array.isArray(data.notifications)) {
                    throw new Error('Invalid notification response.');
                }

                data.notifications.forEach(function (item) {

                    if (!knownIds.has(item.id)) {

                        knownIds.add(item.id);

                        if (!firstLoad) {

                            playNotificationSound(item.priority);

                            showToast(item);
                        }
                    }
                });

                notifications = data.notifications;

                updateCounts(data.counts || {});

                renderNotifications(notifications);

                firstLoad = false;

            } catch (error) {

                console.error('Notification loading error:', error);
            }
        }

        // ---------------------------------------------
        // WEBSOCKET
        // ---------------------------------------------

        function connectNotificationSocket() {

            if (
                manuallyClosed ||
                !window.WebSocket ||
                (
                    socket &&
                    (
                        socket.readyState === WebSocket.OPEN ||
                        socket.readyState === WebSocket.CONNECTING
                    )
                )
            ) {
                return;
            }

            const protocol =
                window.location.protocol === 'https:' ? 'wss:' : 'ws:';

            const socketUrl =
                protocol + '//' + window.location.host +
                '/ws/notifications/';

            try {

                socket = new WebSocket(socketUrl);

            } catch (error) {

                console.error('Notification WebSocket error:', error);

                scheduleReconnect();

                return;
            }

            socket.onopen = function () {

                console.log('Notification WebSocket connected.');

                reconnectDelay = 1000;

                if (reconnectTimer) {
                    clearTimeout(reconnectTimer);
                    reconnectTimer = null;
                }

                loadNotifications();
            };

            socket.onmessage = function (event) {

                try {

                    const data = JSON.parse(event.data);

                    if (
                        data.type !== 'notification' ||
                        !data.notification
                    ) {
                        return;
                    }

                    const item = data.notification;

                    if (knownIds.has(item.id)) {
                        return;
                    }

                    knownIds.add(item.id);

                    notifications.unshift(item);

                    notifications = notifications.slice(0, 20);

                    playNotificationSound(item.priority);

                    showToast(item);

                    renderNotifications(notifications);

                    loadNotifications();

                } catch (error) {

                    console.error(
                        'Notification WebSocket message error:',
                        error
                    );
                }
            };

            socket.onerror = function (error) {

                console.error('Notification WebSocket error:', error);
            };

            socket.onclose = function () {

                console.warn('Notification WebSocket disconnected.');

                socket = null;

                scheduleReconnect();
            };
        }

        function scheduleReconnect() {

            if (manuallyClosed || reconnectTimer) return;

            reconnectTimer = setTimeout(function () {

                reconnectTimer = null;

                connectNotificationSocket();

            }, reconnectDelay);

            reconnectDelay = Math.min(
                reconnectDelay * 2,
                30000
            );
        }

        // ---------------------------------------------
        // TOAST
        // ---------------------------------------------

        function showToast(item) {

            let container = document.getElementById(
                'notificationToastContainer'
            );

            if (!container) {

                container = document.createElement('div');

                container.id = 'notificationToastContainer';

                document.body.appendChild(container);
            }

            const toast = document.createElement('div');

            toast.className =
                'notification-toast ' +
                String(item.priority || 'GENERAL').toLowerCase();

            const heading = document.createElement('div');

            heading.className = 'notification-toast-heading';

            const dot = document.createElement('span');

            dot.className =
                'notification-priority-dot ' +
                String(item.priority || 'GENERAL').toLowerCase();

            const title = document.createElement('strong');

            title.textContent = item.title || 'Notification';

            heading.append(dot, title);

            const message = document.createElement('p');

            message.textContent = item.message || '';

            const timestamp = document.createElement('small');

            timestamp.textContent = formatTimestamp(item.created_at);

            const dismiss = document.createElement('button');

            dismiss.type = 'button';

            dismiss.className = 'notification-toast-dismiss';

            dismiss.textContent = '×';

            dismiss.setAttribute(
                'aria-label',
                'Dismiss notification'
            );

            dismiss.addEventListener('click', function () {
                toast.remove();
            });

            toast.append(
                heading,
                message,
                timestamp,
                dismiss
            );

            container.appendChild(toast);

            setTimeout(function () {

                toast.classList.add('notification-toast-hide');

                setTimeout(function () {
                    toast.remove();
                }, 300);

            }, 6000);
        }

        // ---------------------------------------------
        // MARK AS READ
        // ---------------------------------------------

        async function markAsRead(id) {

            try {

                const response = await fetch(
                    '/notifications/read/' + id + '/',
                    {
                        method: 'POST',
                        headers: getPostHeaders(),
                        credentials: 'same-origin'
                    }
                );

                if (!response.ok) {
                    throw new Error('Could not mark notification as read.');
                }

                const item = notifications.find(
                    notification => notification.id === id
                );

                if (item) {
                    item.is_read = true;
                }

                await loadNotifications();

            } catch (error) {

                console.error('Mark as read error:', error);
            }
        }

        // ---------------------------------------------
        // DELETE ONE
        // ---------------------------------------------

        async function deleteNotification(id) {

            try {

                const response = await fetch(
                    '/notifications/delete/' + id + '/',
                    {
                        method: 'POST',
                        headers: getPostHeaders(),
                        credentials: 'same-origin'
                    }
                );

                if (!response.ok) {
                    throw new Error('Delete failed.');
                }

                selectedIds.delete(id);

                knownIds.delete(id);

                await loadNotifications();

            } catch (error) {

                console.error('Delete notification error:', error);
            }
        }

        // ---------------------------------------------
        // DELETE SELECTED
        // ---------------------------------------------

        async function deleteSelectedNotifications() {

            if (!selectedIds.size) return;

            if (!confirm('Delete the selected notifications?')) {
                return;
            }

            const ids = Array.from(selectedIds);

            try {

                await Promise.all(

                    ids.map(async function (id) {

                        const response = await fetch(
                            '/notifications/delete/' + id + '/',
                            {
                                method: 'POST',
                                headers: getPostHeaders(),
                                credentials: 'same-origin'
                            }
                        );

                        if (!response.ok) {
                            throw new Error(
                                'Could not delete notification ' + id
                            );
                        }
                    })
                );

                ids.forEach(function (id) {
                    knownIds.delete(id);
                });

                selectedIds.clear();

                selectionMode = false;

                await loadNotifications();

            } catch (error) {

                console.error('Delete selected notifications:', error);

                await loadNotifications();
            }
        }

        // ---------------------------------------------
        // DELETE ALL
        // ---------------------------------------------

        async function deleteAllNotifications() {

            if (
                !confirm(
                    'Delete all your notifications? This cannot be undone.'
                )
            ) {
                return;
            }

            try {

                const response = await fetch(
                    '/notifications/delete-all/',
                    {
                        method: 'POST',
                        headers: getPostHeaders(),
                        credentials: 'same-origin'
                    }
                );

                if (!response.ok) {
                    throw new Error('Delete all failed.');
                }

                knownIds.clear();

                selectedIds.clear();

                selectionMode = false;

                await loadNotifications();

            } catch (error) {

                console.error('Delete all notifications:', error);
            }
        }

        // ---------------------------------------------
        // BROADCAST NOTIFICATION
        // ---------------------------------------------

        if (broadcastForm) {

            broadcastForm.addEventListener('submit', async function (event) {

                event.preventDefault();

                const submitButton = broadcastForm.querySelector(
                    '[type="submit"]'
                );

                if (submitButton) {
                    submitButton.disabled = true;
                }

                if (sendStatus) {
                    sendStatus.textContent = 'Sending...';
                }

                try {

                    const response = await fetch(
                        '/notifications/send-broadcast/',
                        {
                            method: 'POST',
                            headers: getPostHeaders(),
                            body: new FormData(broadcastForm),
                            credentials: 'same-origin'
                        }
                    );

                    const data = await response.json();

                    if (!response.ok) {
                        throw new Error(
                            data.message || 'Sending failed.'
                        );
                    }

                    if (sendStatus) {
                        sendStatus.textContent =
                            data.message || 'Notification sent successfully.';
                    }

                    broadcastForm.reset();

                    await loadNotifications();

                    setTimeout(function () {

                        hideElement(sendForm);

                        if (sendStatus) {
                            sendStatus.textContent = '';
                        }

                    }, 1500);

                } catch (error) {

                    if (sendStatus) {
                        sendStatus.textContent = error.message;
                    }

                } finally {

                    if (submitButton) {
                        submitButton.disabled = false;
                    }
                }
            });
        }

        // ---------------------------------------------
        // BELL CLICK
        // ---------------------------------------------

        bell.addEventListener('click', function (event) {

            event.preventDefault();

            event.stopPropagation();

            togglePanel();
        });

        // ---------------------------------------------
        // CLOSE BUTTON
        // ---------------------------------------------

        if (close) {

            close.addEventListener('click', function (event) {

                event.preventDefault();

                event.stopPropagation();

                closePanel();
            });
        }

        // ---------------------------------------------
        // MENU BUTTON
        // ---------------------------------------------

        if (menuButton && menu) {

            menuButton.addEventListener('click', function (event) {

                event.preventDefault();

                event.stopPropagation();

                const isOpen =
                    !menu.hidden &&
                    menu.style.display !== 'none';

                if (isOpen) {
                    hideElement(menu);
                } else {
                    showElement(menu, 'block');
                }
            });
        }

        // ---------------------------------------------
        // CLEAR ALL BUTTON
        // ---------------------------------------------

        if (clearAll) {

            clearAll.addEventListener('click', function (event) {

                event.preventDefault();

                event.stopPropagation();

                if (menu) {
                    hideElement(menu);
                }

                deleteAllNotifications();
            });
        }

        // ---------------------------------------------
        // SEND NOTIFICATION BUTTON
        // ---------------------------------------------

        if (sendOpen && sendForm) {

            sendOpen.addEventListener('click', function (event) {

                event.preventDefault();

                event.stopPropagation();

                if (menu) {
                    hideElement(menu);
                }

                const isOpen =
                    !sendForm.hidden &&
                    sendForm.style.display !== 'none';

                if (isOpen) {
                    hideElement(sendForm);
                } else {
                    showElement(sendForm, 'block');
                }
            });
        }

        // ---------------------------------------------
        // CANCEL SEND
        // ---------------------------------------------

        if (sendCancel && sendForm) {

            sendCancel.addEventListener('click', function (event) {

                event.preventDefault();

                hideElement(sendForm);

                if (broadcastForm) {
                    broadcastForm.reset();
                }

                if (sendStatus) {
                    sendStatus.textContent = '';
                }
            });
        }

        // ---------------------------------------------
        // OUTSIDE CLICK
        // ---------------------------------------------

        document.addEventListener('click', function (event) {

            if (
                !panel.contains(event.target) &&
                !bell.contains(event.target)
            ) {
                closePanel();
            }

            if (
                menu &&
                menuButton &&
                !menu.contains(event.target) &&
                !menuButton.contains(event.target)
            ) {
                hideElement(menu);
            }
        });

        // ---------------------------------------------
        // START
        // ---------------------------------------------

        loadNotifications().then(function () {
            connectNotificationSocket();
        });

        // Fallback refresh

        setInterval(function () {

            if (
                !socket ||
                socket.readyState !== WebSocket.OPEN
            ) {
                loadNotifications();
            }

        }, 60000);

        // ---------------------------------------------
        // CLEANUP
        // ---------------------------------------------

        window.addEventListener('beforeunload', function () {

            manuallyClosed = true;

            if (reconnectTimer) {
                clearTimeout(reconnectTimer);
            }

            if (socket) {
                socket.close();
            }
        });

        console.log('OrbiFlow notifications initialized.');
    }

    // Works whether the script loads before or after DOMContentLoaded.

    if (document.readyState === 'loading') {

        document.addEventListener(
            'DOMContentLoaded',
            initializeNotifications
        );

    } else {

        initializeNotifications();
    }

})();