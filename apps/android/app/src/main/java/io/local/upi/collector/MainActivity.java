package io.local.upi.collector;

import android.app.*;
import android.content.*;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.*;

public final class MainActivity extends Activity {
    private static final int IMPORT=4101, EXPORT=4102, TEMPLATE=4103;
    private static final int BG=Color.rgb(245,248,246), SURFACE=Color.WHITE, INK=Color.rgb(25,46,41), MUTED=Color.rgb(88,109,103), GREEN=Color.rgb(12,84,74), LINE=Color.rgb(220,231,225);
    private SharedPreferences prefs;
    private TextView captureStatus, count;
    private LinearLayout records;
    private Switch capture;
    private boolean busy;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private int dp(float n){return (int)(n*getResources().getDisplayMetrics().density+.5f);}
    private GradientDrawable rounded(int color,int radius,boolean stroke){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));if(stroke)d.setStroke(dp(1),LINE);return d;
    }
    private TextView text(String s,float size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(s);v.setTextColor(color);v.setTextSize(size);
        if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        v.setTextIsSelectable(false);return v;
    }
    private LinearLayout col(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    private void space(LinearLayout parent,int dp){View v=new View(this);parent.addView(v,new LinearLayout.LayoutParams(1,dp(dp)));}
    private void add(LinearLayout parent,View view){parent.addView(view,new LinearLayout.LayoutParams(-1,-2));}
    private LinearLayout card(LinearLayout parent){
        LinearLayout l=col();l.setPadding(dp(16),dp(14),dp(16),dp(14));l.setBackground(rounded(SURFACE,16,true));
        add(parent,l);space(parent,12);return l;
    }
    private Button button(String label,boolean primary,Runnable action){
        Button b=new Button(this);b.setAllCaps(false);b.setText(label);b.setTextSize(14);
        b.setTextColor(primary?Color.WHITE:GREEN);b.setBackground(rounded(primary?GREEN:Color.rgb(231,242,236),10,false));
        b.setMinHeight(dp(48));b.setPadding(dp(12),dp(8),dp(12),dp(8));
        b.setOnClickListener(v->{if(!busy)action.run();else toast("Please wait for the file operation.");});
        return b;
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);prefs=getSharedPreferences(PaymentListener.PREF,MODE_PRIVATE);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackgroundColor(BG);
        LinearLayout root=col();root.setPadding(dp(20),dp(20),dp(20),dp(24));scroll.addView(root,new ScrollView.LayoutParams(-1,-2));
        if(android.os.Build.VERSION.SDK_INT>=35)root.setOnApplyWindowInsetsListener((v,i)->{
            android.graphics.Insets system=i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
            v.setPadding(dp(20)+system.left,dp(20)+system.top,dp(20)+system.right,dp(24)+system.bottom);return i;
        });
        setContentView(scroll);
        add(root,text("UPI COLLECTOR  /  BETA 0.1",12,GREEN,true));space(root,6);
        add(root,text("Transaction inbox",30,INK,true));space(root,6);
        add(root,text("Collect payment observations locally. Nothing is sent to a server.",14,MUTED,false));space(root,18);
        LinearLayout summary=card(root);
        add(summary,text("SAVED OBSERVATIONS",12,MUTED,true));count=text("0",40,GREEN,true);add(summary,count);
        add(summary,text("Not a reconciled ledger. A payment may have multiple observations.",13,MUTED,false));
        LinearLayout live=card(root);
        add(live,text("Future payments",20,INK,true));space(live,6);
        captureStatus=text("",14,MUTED,false);add(live,captureStatus);space(live,10);
        add(live,button("Open notification access settings",true,()->{
            new AlertDialog.Builder(this).setTitle("Allow notification access?")
              .setMessage("Android grants broad notification access. This collector checks the app package first, then reads only selected UPI app alerts. It rejects suspected PIN/OTP alerts and saves only parsed payment fields. You can revoke access at any time. Notifications can be incomplete or missing.")
              .setNegativeButton("Cancel",null).setPositiveButton("Open settings",(d,w)->{
                  try{startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));}
                  catch(ActivityNotFoundException ex){toast("Notification access settings unavailable.");}
              }).show();
        }));space(live,10);
        capture=new Switch(this);capture.setText("Capture future payment alerts");capture.setTextColor(INK);capture.setChecked(prefs.getBoolean("capture",false));add(live,capture);
        capture.setOnCheckedChangeListener((v,checked)->{prefs.edit().putBoolean("capture",checked).apply();updateStatus();});
        space(live,12);add(live,text("Choose the UPI apps to collect from",14,INK,true));
        for(Map.Entry<String,String> e:Core.APPS.entrySet()){
            CheckBox cb=new CheckBox(this);cb.setText(e.getValue());cb.setTextColor(INK);cb.setChecked(prefs.getBoolean(e.getKey(),false));add(live,cb);
            cb.setOnCheckedChangeListener((v,checked)->{prefs.edit().putBoolean(e.getKey(),checked).apply();updateStatus();});
        }
        add(live,text("No app is selected initially. Existing app history will not be fetched by notification access.",12,MUTED,false));
        LinearLayout historic=card(root);
        add(historic,text("Historical records",20,INK,true));space(historic,6);
        add(historic,text("Import the normalized CSV template. Original provider PDF and Excel layouts are not parsed by this beta.",14,MUTED,false));space(historic,12);
        add(historic,button("Import historical CSV",true,()->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("*/*");
            i.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"text/csv","text/comma-separated-values","text/plain","application/octet-stream","application/vnd.ms-excel"});
            startActivityForResult(i,IMPORT);
        }));space(historic,8);
        add(historic,button("Save blank CSV template",false,()->saveFile(TEMPLATE,"upi_import_template.csv")));space(historic,6);
        add(historic,text("Date: YYYY-MM-DD or ISO UTC time. Keep UPI references as text.",12,MUTED,false));
        LinearLayout inbox=card(root);
        add(inbox,text("Recent observations",20,INK,true));space(inbox,10);
        add(inbox,button("Refresh",false,this::refresh));space(inbox,10);
        records=col();add(inbox,records);
        add(root,button("Export saved observations (CSV)",true,()->saveFile(EXPORT,"upi_observations.csv")));space(root,8);
        add(root,button("Delete all local observations",false,()->new AlertDialog.Builder(this).setTitle("Delete local observations?")
            .setMessage("This pauses collection and permanently deletes the records saved by this app. It does not delete anything in your UPI apps or any files you already exported.")
            .setNegativeButton("Cancel",null).setPositiveButton("Delete",(d,w)->{
                capture.setChecked(false);try(Store db=new Store(this)){db.clear();}refresh();
            }).show()));
        space(root,14);add(root,text("Local-only beta • No payment or SMS permissions. Exported files are sensitive; store them privately.",12,MUTED,false));
    }
    private void saveFile(int code,String name){
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("text/csv");i.putExtra(Intent.EXTRA_TITLE,name);startActivityForResult(i,code);
    }
    private void toast(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
    private void updateStatus(){
        NotificationManager nm=getSystemService(NotificationManager.class);
        boolean granted=nm!=null&&nm.isNotificationListenerAccessGranted(new ComponentName(this,PaymentListener.class));
        int selected=0;for(String pkg:Core.APPS.keySet())if(prefs.getBoolean(pkg,false))selected++;
        boolean enabled=prefs.getBoolean("capture",false)&&granted&&selected>0;
        captureStatus.setText((enabled?"Capture requested":"Capture paused")+" • "+selected+" app(s) selected\n"+(granted?"Notification access granted":"Notification access not granted")
            +(enabled?"\nAwaiting matching payment alerts. Delivery is not guaranteed.":""));
    }
    private void refresh(){
        if(isFinishing()||records==null)return;
        updateStatus();
        try(Store db=new Store(this)){
            count.setText(Long.toString(db.count()));records.removeAllViews();
            List<Core.Record> list=db.list(40);
            if(list.isEmpty())add(records,text("No observations yet. Enable capture or import a CSV.",14,MUTED,false));
            for(Core.Record r:list){
                LinearLayout item=col();item.setBackground(rounded(Color.rgb(246,249,247),10,false));item.setPadding(dp(12),dp(10),dp(12),dp(10));
                add(item,text(r.source+"   •   "+r.direction.toUpperCase(Locale.ROOT),12,GREEN,true));space(item,4);
                add(item,text(String.format(Locale.ENGLISH,"₹%,d.%02d",r.paise/100,r.paise%100),23,INK,true));
                if(!r.party.isEmpty())add(item,text(r.party,15,INK,false));
                if(!r.vpa.isEmpty())add(item,text("VPA: "+r.vpa,12,MUTED,false));
                add(item,text(r.status.replace('_',' ')+"  •  "+r.method.replace('_',' '),12,MUTED,false));
                String time=r.time;
                try{time=DateTimeFormatter.ofPattern("dd MMM yyyy, HH:mm",Locale.ENGLISH).withZone(ZoneId.systemDefault()).format(Instant.parse(r.time));}catch(Exception ignored){}
                add(item,text(time+"  ("+r.timeKind.replace('_',' ')+")",12,MUTED,false));
                if(!r.reference.isEmpty())add(item,text("UPI reference: "+r.reference,12,MUTED,false));
                add(records,item);space(records,8);
            }
            if(db.count()>40)add(records,text("Showing latest 40. Export contains all observations.",12,MUTED,false));
        }catch(Exception e){toast("Local storage could not be read.");}
    }
    @Override protected void onResume(){super.onResume();refresh();}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();
        if(request!=IMPORT&&request!=EXPORT&&request!=TEMPLATE)return;
        busy=true;
        new Thread(()->{
            String message;
            try{
                if(request==IMPORT){
                    String csv;
                    try(InputStream in=getContentResolver().openInputStream(uri)){
                        if(in==null)throw new IOException("Unable to open file");
                        ByteArrayOutputStream bytes=new ByteArrayOutputStream();byte[] buf=new byte[8192];int n;
                        while((n=in.read(buf))!=-1){if(bytes.size()+n>5*1024*1024)throw new IOException("CSV exceeds 5 MB");bytes.write(buf,0,n);}
                        csv=bytes.toString("UTF-8");
                    }
                    List<Core.Record> rows=Core.importCsv(csv);
                    try(Store db=new Store(this)){int added=db.addAll(rows);message="Imported "+added+" observations; "+(rows.size()-added)+" duplicates skipped.";}
                }else{
                    try(OutputStream stream=getContentResolver().openOutputStream(uri,"wt")){
                        if(stream==null)throw new IOException("Unable to write file");
                        try(Writer w=new OutputStreamWriter(stream,StandardCharsets.UTF_8)){
                            if(request==TEMPLATE)w.write(Core.IMPORT_HEADER+"\r\n");
                            else{w.write(Core.HEADER+"\r\n");try(Store db=new Store(this)){for(Core.Record r:db.list(0))w.write(Core.csvLine(r.columns()));}}
                        }
                    }
                    message="CSV saved to the location you selected.";
                }
            }catch(Exception e){message=request==IMPORT?"Import failed. "+e.getMessage():"Export failed. Verify destination and retry.";}
            final String m=message;
            handler.post(()->{busy=false;if(!isFinishing()){refresh();toast(m);}});
        },"collector-file-operation").start();
    }
}
