package io.local.upi.collector;

import java.io.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.*;
import java.util.regex.*;

final class Core {
    static final Map<String,String> APPS;
    static {
        Map<String,String> m = new LinkedHashMap<>();
        m.put("com.google.android.apps.nbu.paisa.user","Google Pay");
        m.put("com.phonepe.app","PhonePe");
        m.put("net.one97.paytm","Paytm");
        m.put("com.naviapp","Navi");
        m.put("in.org.npci.upiapp","BHIM");
        m.put("com.dreamplug.androidapp","CRED");
        APPS = Collections.unmodifiableMap(m);
    }
    static final String HEADER = "source,capture_method,event_time,time_kind,amount_paise,direction,status,counterparty,vpa_candidate,upi_reference,record_id";
    static final String IMPORT_HEADER = "source,event_time,amount_inr,direction,status,counterparty,vpa_candidate,upi_reference";
    static final class Record {
        final String id, source, method, time, timeKind, direction, status, party, vpa, reference;
        final long paise;
        Record(String id,String source,String method,String time,String timeKind,long paise,String direction,String status,String party,String vpa,String reference) {
            this.id=id; this.source=source; this.method=method; this.time=time; this.timeKind=timeKind;
            this.paise=paise; this.direction=direction; this.status=status; this.party=party; this.vpa=vpa; this.reference=reference;
        }
        String[] columns() {
            return new String[]{source,method,time,timeKind,Long.toString(paise),direction,status,party,vpa,reference,id};
        }
    }
    static final Pattern SECRET = Pattern.compile("(?i)\\b(?:otp|one[ -]?time (?:password|passcode)|verification code|passcode|cvv|pin|login code)\\b");
    static final Pattern AMOUNT = Pattern.compile("(?i)(?:₹|\\bINR\\b|\\bRs\\.?)(?:\\s*)(([0-9]+(?:,[0-9]+)*)(?:\\.[0-9]{1,2})?)(?![0-9.,])");
    static final Pattern RRN = Pattern.compile("(?i)\\b(?:UPI ref(?:erence)?(?:\\s+(?:no|number|id))?\\.?|UTR(?:\\s+(?:no|number))?\\.?|RRN|bank reference(?:\\s+(?:no|number))?)\\s*[:#-]?\\s*(\\d{12})\\b");
    static final Pattern VPA = Pattern.compile("(?i)\\b(?:UPI ID|VPA)\\s*[:#-]?\\s*([a-z0-9._-]{1,64}@[a-z0-9.-]{1,64})\\b");
    static final Pattern PAID = Pattern.compile("(?i)\\b(?:paid|sent|debited|payment to)\\b");
    static final Pattern RECEIVED = Pattern.compile("(?i)\\b(?:received|credited|payment from)\\b");
    static final Pattern FAIL = Pattern.compile("(?i)\\b(?:failed|unsuccessful|declined|cancelled|canceled)\\b");
    static final Pattern PENDING = Pattern.compile("(?i)\\b(?:pending|processing|in progress)\\b");
    static final Pattern SUCCESS = Pattern.compile("(?i)\\b(?:successful|success|successfully|completed|paid|sent|received|credited|debited)\\b");
    static final Pattern EXCLUDE = Pattern.compile("(?i)\\b(?:cashback|reward|offer|collect request|payment request|request(?:ed)? money|requested|reminder|refund|reversal|reversed|balance|due|bill reminder|autopay mandate|limit)\\b");
    static final Pattern PARTY_OUT = Pattern.compile("(?i)\\b(?:paid|sent|payment)\\b[^\\n]{0,100}?\\bto\\s+([^\\n;:|]{1,100})");
    static final Pattern PARTY_IN = Pattern.compile("(?i)\\b(?:received|credited|payment)\\b[^\\n]{0,100}?\\bfrom\\s+([^\\n;:|]{1,100})");
    static String group(Pattern p,String s) { Matcher m=p.matcher(s); return m.find()?m.group(1):""; }
    static String clean(String s,int max) {
        if(s==null) return "";
        s=s.replaceAll("[\\p{Cntrl}\\p{Cf}]"," ").trim();
        return s.length()>max?s.substring(0,max):s;
    }
    static long paise(String s) {
        if(!s.matches("[0-9]+(?:\\.[0-9]{1,2})?")) throw new IllegalArgumentException("Invalid amount");
        long p=new BigDecimal(s).movePointRight(2).longValueExact();
        if(p<=0 || p>1000000000000L) throw new IllegalArgumentException("Invalid amount");
        return p;
    }
    static String hash(String s) {
        try {
            byte[] bytes=MessageDigest.getInstance("SHA-256").digest(s.getBytes(StandardCharsets.UTF_8));
            StringBuilder b=new StringBuilder();
            for(byte v:bytes)b.append(String.format(Locale.ROOT,"%02x",v&255));
            return b.toString();
        } catch(Exception e){throw new IllegalStateException(e);}
    }
    static String identifier(String source,String reference,long paise,String direction,String status,String fallback) {
        return hash(reference.isEmpty()?"observation|"+source+"|"+fallback:
            "reference|"+source+"|"+reference+"|"+paise+"|"+direction+"|"+status);
    }
    static Record parseNotification(String pkg,String title,String message,long posted,String key) {
        if(!APPS.containsKey(pkg))return null;
        String s=clean(title,400)+"\n"+clean(message,1200);
        if(SECRET.matcher(s).find()||EXCLUDE.matcher(s).find())return null;
        boolean out=PAID.matcher(s).find(), in=RECEIVED.matcher(s).find();
        if(out==in)return null;
        String direction=out?"debit":"credit";
        String status=FAIL.matcher(s).find()?"failed":PENDING.matcher(s).find()?"pending":SUCCESS.matcher(s).find()?"reported_success":"";
        if(status.isEmpty())return null;
        Matcher a=AMOUNT.matcher(s);
        if(!a.find())return null;
        String value=a.group(1);
        // Reject ambiguous alerts with more than one distinct currency value.
        long p;
        try {
            p=paise(value.replace(",",""));
            while(a.find())if(p!=paise(a.group(1).replace(",","")))return null;
        }catch(Exception e){return null;}
        String ref=group(RRN,s);
        String vpa=group(VPA,s);
        String party=group(out?PARTY_OUT:PARTY_IN,s)
                .replaceFirst("(?i)\\s+(?:on|via|using|through|UPI ID|UPI ref|UTR|RRN)\\b.*$","")
                .replaceFirst("[.!,]+$","");
        party=clean(party,100);
        String source=APPS.get(pkg), time=Instant.ofEpochMilli(posted).toString();
        String id=identifier(source,ref,p,direction,status,key+"|"+posted+"|"+p+"|"+direction+"|"+status);
        return new Record(id,source,"notification",time,"notification_posted",p,direction,status,party,vpa,ref);
    }

    // A bounded RFC 4180-style CSV parser, retaining escaped quotes and multiline fields.
    static List<List<String>> csv(String raw) {
        if(raw.startsWith("\uFEFF"))raw=raw.substring(1);
        List<List<String>> rows=new ArrayList<>();
        List<String> row=new ArrayList<>(); StringBuilder cell=new StringBuilder();
        boolean quoted=false,closed=false;
        for(int i=0;i<raw.length();i++){
            char c=raw.charAt(i);
            if(quoted){
                if(c=='"'){
                    if(i+1<raw.length()&&raw.charAt(i+1)=='"'){cell.append('"');i++;}
                    else {quoted=false;closed=true;}
                }else cell.append(c);
            }else if(c==',' || c=='\r' || c=='\n'){
                row.add(cell.toString());cell.setLength(0);closed=false;
                if(c!=','){
                    if(c=='\r'&&i+1<raw.length()&&raw.charAt(i+1)=='\n')i++;
                    rows.add(row);row=new ArrayList<>();
                    if(rows.size()>20001)throw new IllegalArgumentException("Too many CSV rows");
                }
            }else if(c=='"'&&cell.length()==0&&!closed){quoted=true;}
            else if(c=='"'||closed)throw new IllegalArgumentException("Malformed CSV quoting");
            else cell.append(c);
            if(cell.length()>4096||row.size()>32)throw new IllegalArgumentException("CSV field too large");
        }
        if(quoted)throw new IllegalArgumentException("Unclosed CSV quote");
        if(cell.length()>0||!row.isEmpty()||closed){row.add(cell.toString());rows.add(row);}
        return rows;
    }
    static List<Record> importCsv(String raw){
        List<List<String>> rows=csv(raw); List<Record> out=new ArrayList<>();
        if(rows.isEmpty()||!String.join(",",rows.get(0)).equals(IMPORT_HEADER))
            throw new IllegalArgumentException("CSV header does not match the import template");
        String fileHash=hash(raw.startsWith("\uFEFF")?raw.substring(1):raw);
        for(int i=1;i<rows.size();i++){
            List<String> r=rows.get(i);
            if(r.size()==1&&r.get(0).isEmpty())continue;
            try {
                if(r.size()!=8)throw new IllegalArgumentException("8 columns required");
                String source=r.get(0).trim(),given=r.get(1).trim();
                boolean dateOnly=given.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}");
                String time=dateOnly?java.time.LocalDate.parse(given).toString():Instant.parse(given).toString();
                if(!APPS.containsValue(source))throw new IllegalArgumentException("Unknown source app");
                long p=paise(r.get(2).trim());
                String d=r.get(3).trim().toLowerCase(Locale.ROOT),st=r.get(4).trim().toLowerCase(Locale.ROOT);
                if(!Arrays.asList("debit","credit").contains(d)||!Arrays.asList("reported_success","failed","pending","unknown").contains(st))throw new IllegalArgumentException("Invalid direction/status");
                String party=clean(r.get(5),100),vpa=clean(r.get(6),130),ref=r.get(7).trim();
                if(!ref.isEmpty()&&!ref.matches("[0-9]{12}"))throw new IllegalArgumentException("Reference must be 12 digits or blank");
                if(!vpa.isEmpty()&&!vpa.matches("[A-Za-z0-9._-]{1,64}@[A-Za-z0-9.-]{1,64}"))throw new IllegalArgumentException("Invalid VPA candidate");
                if(SECRET.matcher(party).find())throw new IllegalArgumentException("Sensitive field rejected");
                out.add(new Record(identifier(source+"|csv_import",ref,p,d,st,fileHash+"|"+i),source,"csv_import",time,dateOnly?"user_supplied_date":"user_supplied_time",p,d,st,party,vpa,ref));
            }catch(Exception e){throw new IllegalArgumentException("Invalid CSV row "+(i+1)+": "+e.getMessage());}
        }
        return out;
    }
    static String csvLine(String[] cells){
        StringJoiner out=new StringJoiner(",");
        for(String s:cells){
            // Protect spreadsheet software from formula execution on opening the export.
            if(!s.isEmpty()&&"=+-@\t\r".indexOf(s.charAt(0))>=0)s="'"+s;
            out.add("\""+s.replace("\"","\"\"")+"\"");
        }
        return out.toString()+"\r\n";
    }
}
