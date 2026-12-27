package local.finora;

import java.io.*;
import java.net.*;
import java.security.*;
import java.util.Arrays;
import javax.crypto.*;
import javax.crypto.spec.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** 手机传输层使用共享密钥验证挑战和回执。 */
final class Wire {
    static final int PORT=38471, TIMEOUT=8000;
    /** 只解析数字私网地址，拒绝域名和公网路由。 */
    static InetAddress address(String host) throws IOException {
        if(!host.matches("[0-9]{1,3}([.][0-9]{1,3}){3}")) throw new IOException();
        InetAddress ip=InetAddress.getByName(host);
        if(!ip.isSiteLocalAddress() && !ip.isLoopbackAddress()) throw new IOException();
        return ip;
    }

    /** 发送加密数组，网络或认证失败抛异常，调用者保留队列。 */
    static void send(String host,String hex,String json) throws Exception {
        if(!hex.matches("[0-9a-fA-F]{32}")) throw new IOException();
        byte[] key=new byte[16];
        for(int i=0;i<16;i++) key[i]=(byte)Integer.parseInt(hex.substring(i*2,i*2+2),16);
        SecretKeySpec secret=new SecretKeySpec(key,"AES");
        try(Socket socket=new Socket()) {
            socket.connect(new InetSocketAddress(address(host),PORT),TIMEOUT);
            socket.setSoTimeout(TIMEOUT);
            DataInputStream in=new DataInputStream(socket.getInputStream());
            DataOutputStream out=new DataOutputStream(socket.getOutputStream());
            byte[] challenge=new byte[32];
            in.readFully(challenge);
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE,secret);
            byte[] nonce=c.getIV();
            c.updateAAD("send".getBytes(UTF_8));
            c.updateAAD(challenge);
            byte[] payload=c.doFinal(json.getBytes(UTF_8));
            out.writeInt(nonce.length+payload.length);
            out.write(nonce);
            out.write(payload);
            byte[] iv=new byte[12],ack=new byte[18];
            in.readFully(iv);
            in.readFully(ack);
            c.init(Cipher.DECRYPT_MODE,secret,new GCMParameterSpec(128,iv));
            c.updateAAD("ack".getBytes(UTF_8));
            c.updateAAD(challenge);
            c.updateAAD(nonce);
            if(!Arrays.equals(c.doFinal(ack),"OK".getBytes(UTF_8))) throw new IOException();
        }
    }
}
