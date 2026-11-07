package com.mindgap.iris;

import com.getcapacitor.JSObject;

/** A single user-invoked capture, retained until the web conversation is ready. */
final class EdgeInbox {
    private static JSObject pending;
    static synchronized void offer(int id,String image,boolean hadCall,boolean wasMuted){
        pending=new JSObject();pending.put("id",id);pending.put("foreground",image!=null);pending.put("image",image==null?"":image);pending.put("hadCall",hadCall);pending.put("wasMuted",wasMuted);
    }
    static synchronized JSObject take(){JSObject result=pending;pending=null;return result;}
    static synchronized void clear(){pending=null;}
    private EdgeInbox(){}
}
