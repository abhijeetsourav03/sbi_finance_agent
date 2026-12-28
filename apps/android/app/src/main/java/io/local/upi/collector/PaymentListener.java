package io.local.upi.collector;

import android.app.Notification;
import android.os.Bundle;
import android.content.SharedPreferences;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

public final class PaymentListener extends NotificationListenerService {
    static final String PREF="collector_settings";
    @Override public void onNotificationPosted(StatusBarNotification sbn){
        if(sbn==null)return;
        String pkg=sbn.getPackageName();
        // Never inspect the contents of a notification from an unselected app.
        if(!Core.APPS.containsKey(pkg))return;
        SharedPreferences p=getSharedPreferences(PREF,MODE_PRIVATE);
        if(!p.getBoolean("capture",false)||!p.getBoolean(pkg,false))return;
        Notification n=sbn.getNotification();
        if(n==null||(n.flags&Notification.FLAG_GROUP_SUMMARY)!=0)return;
        Bundle extra=n.extras;if(extra==null)return;
        CharSequence title=extra.getCharSequence(Notification.EXTRA_TITLE), big=extra.getCharSequence(Notification.EXTRA_BIG_TEXT), small=extra.getCharSequence(Notification.EXTRA_TEXT);
        CharSequence body=big==null?small:big;
        Core.Record row=Core.parseNotification(pkg,title==null?"":title.toString(),body==null?"":body.toString(),sbn.getPostTime(),sbn.getKey());
        if(row!=null){try(Store db=new Store(this)){db.add(row);}catch(RuntimeException ex){/* Never log financial data. */}}
    }
}
