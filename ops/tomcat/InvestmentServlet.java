package investment;

import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.channels.Channels;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/** The shared JVM holds no Investment database settings. One connection carries one request. */
public final class InvestmentServlet extends HttpServlet {
    private static final int MAX_REQUEST = 73_000;
    private static final int MAX_RESPONSE = 16 * 1024 * 1024;
    private static final UnixDomainSocketAddress SOCKET =
            UnixDomainSocketAddress.of("/run/investment-wsgi.sock");
    private final Semaphore slots = new Semaphore(2, true);
    private ScheduledThreadPoolExecutor deadlines;

    @Override
    public void init() {
        deadlines = new ScheduledThreadPoolExecutor(1);
        deadlines.setRemoveOnCancelPolicy(true);
    }

    @Override
    public void destroy() {
        deadlines.shutdownNow();
    }

    @Override
    protected void service(HttpServletRequest request, HttpServletResponse response) throws IOException {
        if (request.getContentLengthLong() > MAX_REQUEST) {
            response.sendError(413);
            return;
        }
        byte[] body = request.getInputStream().readNBytes(MAX_REQUEST + 1);
        if (body.length > MAX_REQUEST) {
            response.sendError(413);
            return;
        }
        try {
            if (!slots.tryAcquire(1500, TimeUnit.MILLISECONDS)) {
                response.sendError(503);
                return;
            }
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            response.sendError(503);
            return;
        }

        int status;
        List<String[]> headers = new ArrayList<>();
        byte[] payload;
        try (var channel = SocketChannel.open(StandardProtocolFamily.UNIX)) {
            var deadline = deadlines.schedule(() -> {
                try { channel.close(); } catch (IOException ignored) { }
            }, 25, TimeUnit.SECONDS);
            try {
                channel.connect(SOCKET);
                var output = new DataOutputStream(new BufferedOutputStream(Channels.newOutputStream(channel)));
                writeString(output, request.getMethod());
                writeString(output, request.getRequestURI());
                writeString(output, request.getQueryString());
                // The private peer field accepts an optional, non-address suffix.
                // Deploy the compatible reader first. Never forward user-provided content.
                String id = request.getHeader("X-Obs-Id");
                String peer = request.getRemoteAddr();
                writeString(output, id != null && id.matches("[a-f0-9]{32}") ? peer + "|" + id : peer);
                writeString(output, request.getHeader("Host"));
                writeString(output, request.getHeader("Cookie"));
                writeString(output, request.getHeader("Origin"));
                writeString(output, request.getHeader("X-CSRF-Token"));
                writeString(output, request.getHeader("X-Real-IP"));
                writeString(output, request.getContentType());
                output.writeInt(body.length);
                output.write(body);
                output.flush();

                var input = new DataInputStream(new BufferedInputStream(Channels.newInputStream(channel)));
                status = input.readInt();
                int count = input.readInt();
                if (status < 100 || status > 599 || count < 0 || count > 32) {
                    throw new IOException("Invalid Investment response");
                }
                for (int i = 0; i < count; i++) {
                    headers.add(new String[] {readString(input), readString(input)});
                }
                payload = readBytes(input, MAX_RESPONSE);
            } finally {
                deadline.cancel(false);
            }
        } catch (IOException error) {
            // A write may already have committed. Never retry the frame.
            log("Investment request did not complete", error);
            response.sendError(503);
            return;
        } finally {
            slots.release();
        }
        response.setStatus(status);
        for (String[] header : headers) response.addHeader(header[0], header[1]);
        if (payload.length > 0) response.getOutputStream().write(payload);
    }

    private static void writeString(DataOutputStream output, String value) throws IOException {
        byte[] bytes = Objects.requireNonNullElse(value, "").getBytes(StandardCharsets.UTF_8);
        output.writeInt(bytes.length);
        output.write(bytes);
    }

    private static String readString(DataInputStream input) throws IOException {
        return new String(readBytes(input, 16_384), StandardCharsets.UTF_8);
    }

    private static byte[] readBytes(DataInputStream input, int limit) throws IOException {
        int length = input.readInt();
        if (length < 0 || length > limit) throw new IOException("Invalid response size");
        byte[] bytes = new byte[length];
        input.readFully(bytes);
        return bytes;
    }
}
