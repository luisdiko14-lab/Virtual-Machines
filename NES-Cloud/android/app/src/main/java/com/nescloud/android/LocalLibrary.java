package com.nescloud.android;
import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.*;
import org.json.JSONObject;

/** Local-only ROM library with five independent save slots and user-initiated backup. */
public final class LocalLibrary {
 private static final int MAX_ARCHIVE=64*1024*1024,MAX_ROM=32*1024*1024;
 private final File roms,saves;
 public static final class Game{public final String id,title;public final long bytes;Game(String i,String t,long b){id=i;title=t;bytes=b;}}
 public LocalLibrary(Context c){roms=new File(c.getFilesDir(),"roms");saves=new File(c.getFilesDir(),"saves");roms.mkdirs();saves.mkdirs();}
 public synchronized List<Game> importStream(InputStream in,String name)throws IOException{
  byte[] src=read(in,MAX_ARCHIVE);List<Game> out=new ArrayList<>();String n=name==null?"":name.toLowerCase(Locale.ROOT);
  if(n.endsWith(".zip")||isZip(src)){try(ZipInputStream z=new ZipInputStream(new ByteArrayInputStream(src))){ZipEntry e;int total=0;while((e=z.getNextEntry())!=null){if(e.isDirectory()||!e.getName().toLowerCase(Locale.ROOT).endsWith(".nes"))continue;byte[] b=read(z,MAX_ROM);total+=b.length;if(total>MAX_ARCHIVE)throw new IOException("ZIP ROM data exceeds 64 MiB.");if(validRom(b))out.add(store(b,title(e.getName())));}}}
  else if(validRom(src))out.add(store(src,title(name)));else throw new IOException("Not a valid NES ROM or ZIP archive.");
  if(out.isEmpty())throw new IOException("No valid .nes files found.");return out;
 }
 public synchronized List<Game> listGames(){File[] fs=roms.listFiles((d,n)->n.endsWith(".nes"));List<Game> out=new ArrayList<>();if(fs!=null)for(File f:fs){String id=f.getName().replace(".nes",""),t=id;File m=new File(roms,id+".json");if(m.isFile())try(FileInputStream in=new FileInputStream(m)){t=new String(read(in,16384),StandardCharsets.UTF_8);}catch(Exception ignored){}out.add(new Game(id,t,f.length()));}out.sort(Comparator.comparing(g->g.title.toLowerCase(Locale.ROOT)));return out;}
 public synchronized String getRomBase64(String id)throws IOException{return android.util.Base64.encodeToString(readRom(id),android.util.Base64.NO_WRAP);}
 public synchronized String getSaveJson(String id,int slot){File f=saveFile(id,slot);if(!f.isFile())return "";try(FileInputStream in=new FileInputStream(f)){return new String(read(in,4*1024*1024),StandardCharsets.UTF_8);}catch(Exception e){return "";}}
 public synchronized void saveState(String id,int slot,String json)throws IOException{
  if(!validId(id)||slot<1||slot>5)throw new IOException("Invalid save slot.");if(json==null||json.isEmpty()||json.length()>4*1024*1024)throw new IOException("Save state empty or too large.");
  JSONObject o;try{o=new JSONObject(json);}catch(Exception e){throw new IOException("Invalid save JSON.",e);}if(!(o.opt("state") instanceof JSONObject))throw new IOException("Missing emulator state.");
  File tmp=new File(saves,id+"-"+slot+".tmp"),target=saveFile(id,slot);try(FileOutputStream out=new FileOutputStream(tmp)){out.write(json.getBytes(StandardCharsets.UTF_8));out.getFD().sync();}
  if(!tmp.renameTo(target)){try(FileInputStream in=new FileInputStream(tmp);FileOutputStream out=new FileOutputStream(target)){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}tmp.delete();}
 }
 public synchronized void exportBackup(OutputStream out)throws IOException{try(ZipOutputStream z=new ZipOutputStream(out)){addFolder(z,roms,"roms/");addFolder(z,saves,"saves/");z.finish();}}
 private void addFolder(ZipOutputStream z,File dir,String prefix)throws IOException{File[] fs=dir.listFiles();if(fs==null)return;for(File f:fs)if(f.isFile()&&(prefix.equals("roms/")||f.getName().endsWith(".json"))){z.putNextEntry(new ZipEntry(prefix+f.getName()));try(FileInputStream in=new FileInputStream(f)){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)z.write(b,0,n);}z.closeEntry();}}
 public synchronized void importBackup(InputStream in)throws IOException{try(ZipInputStream z=new ZipInputStream(in)){ZipEntry e;int total=0;while((e=z.getNextEntry())!=null){if(e.isDirectory())continue;String n=e.getName().replace('\\','/');if(n.contains("..")||n.startsWith("/")||!(n.startsWith("roms/")||n.startsWith("saves/")))continue;byte[] b=read(z,MAX_ARCHIVE);total+=b.length;if(total>MAX_ARCHIVE)throw new IOException("Backup exceeds 64 MiB.");String base=n.substring(n.indexOf('/')+1);if(n.startsWith("roms/")&&base.matches("[a-f0-9]{32}\\.(nes|json)")){if(base.endsWith(".nes")&&!validRom(b))continue;write(new File(roms,base),b);}else if(n.startsWith("saves/")&&base.matches("[a-f0-9]{32}-[1-5]\\.json")){try{if(new JSONObject(new String(b,StandardCharsets.UTF_8)).opt("state") instanceof JSONObject)write(new File(saves,base),b);}catch(Exception ignored){}}}}}
 private byte[] readRom(String id)throws IOException{if(!validId(id))throw new IOException("Invalid game ID.");File f=new File(roms,id+".nes");if(!f.isFile())throw new IOException("Game not found.");try(FileInputStream in=new FileInputStream(f)){return read(in,MAX_ROM);}}
 private Game store(byte[] b,String t)throws IOException{String id=UUID.randomUUID().toString().replace("-","");write(new File(roms,id+".nes"),b);write(new File(roms,id+".json"),t.getBytes(StandardCharsets.UTF_8));return new Game(id,t,b.length);}
 private File saveFile(String id,int slot){return new File(saves,id+"-"+slot+".json");}
 private static void write(File f,byte[] b)throws IOException{try(FileOutputStream o=new FileOutputStream(f)){o.write(b);o.getFD().sync();}}
 private static boolean validId(String s){return s!=null&&s.matches("[a-f0-9]{32}");}
 private static boolean isZip(byte[] b){return b.length>=4&&b[0]=='P'&&b[1]=='K'&&(b[2]==3||b[2]==5||b[2]==7);}
 private static boolean validRom(byte[] b){if(b==null||b.length<16||b.length>MAX_ROM||b[0]!='N'||b[1]!='E'||b[2]!='S'||b[3]!=0x1a)return false;int p=b[4]&255,c=b[5]&255;if(p==0)return false;long size=16L+p*16384L+c*8192L+((b[6]&4)!=0?512:0);return size<=b.length&&size<=MAX_ROM;}
 private static String title(String s){if(s==null||s.isEmpty())return "Untitled";String b=new File(s.replace('\\','/')).getName();int d=b.lastIndexOf('.');if(d>0)b=b.substring(0,d);b=b.replaceAll("[^A-Za-z0-9 _().-]","_").trim();return b.isEmpty()?"Untitled":b.substring(0,Math.min(80,b.length()));}
 private static byte[] read(InputStream in,int max)throws IOException{ByteArrayOutputStream o=new ByteArrayOutputStream();byte[] b=new byte[8192];int n,total=0;while((n=in.read(b))!=-1){total+=n;if(total>max)throw new IOException("File size limit exceeded.");o.write(b,0,n);}return o.toByteArray();}
}